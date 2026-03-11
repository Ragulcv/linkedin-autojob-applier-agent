from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from agents.models import JobListing
from browser.session import LinkedInBrowser
from config import ApplySettings, ProfileSettings
from db.store import JobStore
from llm.decision_maker import DecisionMaker

logger = logging.getLogger(__name__)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower()).strip()


def extract_first_number(value: str) -> int | None:
    match = re.search(r"(\d+)", value)
    return int(match.group(1)) if match else None


@dataclass(frozen=True)
class FieldAnswerResolver:
    profile: ProfileSettings

    def text_answer(self, label: str) -> str | None:
        normalized = normalize_text(label)
        mapping = (
            ("phone", self.profile.phone),
            ("mobile", self.profile.phone),
            ("email", self.profile.email),
            ("year", self.profile.years_experience),
            ("experience", self.profile.years_experience),
            ("city", self.profile.city),
            ("linkedin", self.profile.linkedin_url),
            ("website", self.profile.website_url),
            ("portfolio", self.profile.website_url),
            ("salary", self.profile.salary_expectation),
            ("compensation", self.profile.salary_expectation),
        )
        for key, value in mapping:
            if key in normalized and value:
                return value
        return None

    def boolean_answer(self, label: str) -> bool | None:
        normalized = normalize_text(label)
        if any(term in normalized for term in ("sponsorship", "require visa", "need visa")):
            return self.profile.needs_visa_sponsorship
        if any(term in normalized for term in ("authorized to work", "legally authorized", "work in the us")):
            return self.profile.authorized_to_work_in_us
        if "relocat" in normalized:
            return self.profile.willing_to_relocate
        return None

    def select_option(self, label: str, options: list[str]) -> str | None:
        boolean_choice = self.boolean_answer(label)
        if boolean_choice is not None:
            return self._pick_yes_no_option(options, boolean_choice)

        normalized = normalize_text(label)
        if any(term in normalized for term in ("year", "experience")):
            target = extract_first_number(self.profile.years_experience) or 0
            return self._pick_numeric_option(options, target)
        if any(term in normalized for term in ("salary", "compensation")) and self.profile.salary_expectation:
            target = extract_first_number(self.profile.salary_expectation) or 0
            return self._pick_numeric_option(options, target)
        return None

    def radio_option(self, label: str, options: list[str]) -> str | None:
        boolean_choice = self.boolean_answer(label)
        if boolean_choice is not None:
            return self._pick_yes_no_option(options, boolean_choice)
        return self.select_option(label, options)

    @staticmethod
    def _pick_yes_no_option(options: list[str], desired: bool) -> str | None:
        preferred = ("yes", "true") if desired else ("no", "false")
        for option in options:
            normalized = normalize_text(option)
            if any(token in normalized for token in preferred):
                return option
        return None

    @staticmethod
    def _pick_numeric_option(options: list[str], target: int) -> str | None:
        if target <= 0:
            return None
        best_option: str | None = None
        for option in options:
            normalized = normalize_text(option)
            numbers = [int(match) for match in re.findall(r"\d+", normalized)]
            if not numbers:
                continue
            if "10+" in normalized or "+" in normalized:
                if target >= numbers[0]:
                    best_option = option
            elif len(numbers) >= 2 and numbers[0] <= target <= numbers[1]:
                return option
            elif len(numbers) == 1 and target == numbers[0]:
                return option
        return best_option


class JobApplier:
    def __init__(
        self,
        browser: LinkedInBrowser,
        store: JobStore,
        profile: ProfileSettings,
        decision_maker: DecisionMaker,
        settings: ApplySettings,
    ):
        self.browser = browser
        self.page = browser.page
        self.store = store
        self.profile = profile
        self.decision_maker = decision_maker
        self.settings = settings
        self.resolver = FieldAnswerResolver(profile)

    async def apply_to_job(
        self,
        job: JobListing,
        match_score: int = 0,
        decision_reason: str = "",
        red_flags: list[str] | None = None,
    ) -> str:
        if self.page is None:
            raise RuntimeError("Browser page is not initialized.")

        if self.store.has_applied(job.job_id, job.url):
            return "skipped_already_applied"
        if not job.is_easy_apply:
            self.store.save_job(job, "skipped_not_easy_apply", match_score=match_score)
            return "skipped_not_easy_apply"

        notes: dict[str, object] = {
            "decision_reason": decision_reason,
            "red_flags": red_flags or [],
        }

        try:
            await self.page.goto(job.url, wait_until="domcontentloaded")
            await self.browser.human_delay(2.0, 4.0)
            button = await self._find_easy_apply_button()
            if button is None:
                notes["reason"] = "Easy Apply button not found."
                self.store.save_job(job, "failed", match_score=match_score, notes=notes)
                return "failed"

            await button.click()
            await self.browser.human_delay(1.0, 2.0)
            status, extra_notes = await self._complete_application(job)
            notes.update(extra_notes)
        except Exception as exc:
            logger.exception("Application flow failed for %s", job.url)
            notes["reason"] = str(exc)
            notes["artifacts"] = await self.browser.capture_debug_artifacts(
                job.job_id or job.title
            )
            self.store.save_job(job, "failed", match_score=match_score, notes=notes)
            return "failed"

        if status != "applied" and "artifacts" not in notes:
            notes["artifacts"] = await self.browser.capture_debug_artifacts(
                job.job_id or job.title
            )
        self.store.save_job(job, status, match_score=match_score, notes=notes)
        return status

    async def _find_easy_apply_button(self):
        if self.page is None:
            return None
        selector = (
            'button.jobs-apply-button, '
            'button[aria-label*="Easy Apply"], '
            'button:has-text("Easy Apply")'
        )
        button = self.page.locator(selector).first
        return button if await button.count() > 0 else None

    async def _complete_application(self, job: JobListing) -> tuple[str, dict[str, object]]:
        notes: dict[str, object] = {}
        for _ in range(self.settings.max_apply_steps):
            if await self._success_visible():
                return "applied", notes

            manual_review_reason = await self._fill_current_step_fields(job)
            if manual_review_reason:
                notes["reason"] = manual_review_reason
                return "manual_review", notes

            action = await self._find_primary_action()
            if action is None:
                notes["reason"] = "No next/review/submit button was found."
                return "manual_review", notes

            action_text = normalize_text(await action.inner_text())
            await action.click()
            await self.browser.human_delay(1.0, 2.0)
            errors = await self._collect_form_errors()
            if errors:
                notes["reason"] = f"Validation errors: {errors}"
                return "manual_review", notes

            if "submit" in action_text:
                if await self._success_visible():
                    return "applied", notes
                notes["reason"] = "Submit clicked but success confirmation was not detected."
                return "manual_review", notes

        notes["reason"] = "Exceeded maximum application steps."
        return "manual_review", notes

    async def _fill_current_step_fields(self, job: JobListing) -> str | None:
        modal = self.page.locator(".jobs-easy-apply-content, [role='dialog']").first
        if await modal.count() == 0:
            return "Easy Apply modal was not found."

        manual_review_reason = await self._handle_terms_checkboxes(modal)
        if manual_review_reason:
            return manual_review_reason

        manual_review_reason = await self._handle_file_uploads(modal)
        if manual_review_reason:
            return manual_review_reason

        for select in await modal.locator("select").all():
            reason = await self._handle_select(select)
            if reason:
                return reason

        reason = await self._handle_radio_groups(modal)
        if reason:
            return reason

        text_selector = "input:not([type=hidden]):not([type=radio]):not([type=checkbox]):not([type=file]), textarea"
        for field in await modal.locator(text_selector).all():
            reason = await self._handle_text_field(field, job)
            if reason:
                return reason
        return None

    async def _handle_terms_checkboxes(self, modal) -> str | None:
        for checkbox in await modal.locator("input[type=checkbox]").all():
            label = await self._field_label(checkbox)
            normalized = normalize_text(label)
            if any(term in normalized for term in ("terms", "privacy", "policy", "consent")):
                if not await checkbox.is_checked():
                    await checkbox.check()
        return None

    async def _handle_file_uploads(self, modal) -> str | None:
        for upload in await modal.locator("input[type=file]").all():
            label = await self._field_label(upload)
            normalized = normalize_text(label)
            if "resume" in normalized:
                if self.profile.resume_path is None:
                    return "Resume upload required but PROFILE_RESUME_PATH is not configured."
                await upload.set_input_files(str(self.profile.resume_path))
            else:
                return f"Unsupported file upload field: {label or 'unknown'}"
        return None

    async def _handle_select(self, field) -> str | None:
        label = await self._field_label(field)
        options = [
            option
            for option in await field.locator("option").all_inner_texts()
            if normalize_text(option) not in {"", "select an option", "choose an option"}
        ]
        if not options:
            return None
        choice = self.resolver.select_option(label, options)
        if choice is None and self.settings.manual_review_on_unknown:
            return f"Unable to map dropdown '{label}'."
        if choice is not None:
            await field.select_option(label=choice)
        return None

    async def _handle_radio_groups(self, modal) -> str | None:
        groups = await modal.locator("fieldset, [data-test-form-builder-radio-button-form-component]").all()
        for group in groups:
            options = [option for option in await group.locator("label").all_inner_texts() if normalize_text(option)]
            if not options:
                continue
            label = normalize_text(await group.inner_text())
            choice = self.resolver.radio_option(label, options)
            if choice is None and self.settings.manual_review_on_unknown:
                return f"Unable to map radio group '{label}'."
            if choice is not None:
                for option in await group.locator("label").all():
                    if normalize_text(await option.inner_text()) == normalize_text(choice):
                        await option.click()
                        break
        return None

    async def _handle_text_field(self, field, job: JobListing) -> str | None:
        if await field.input_value():
            return None
        label = await self._field_label(field)
        text_answer = self.resolver.text_answer(label)
        if text_answer:
            await field.fill(text_answer)
            return None

        field_tag = await field.evaluate("(element) => element.tagName.toLowerCase()")
        if field_tag == "textarea" or any(
            term in normalize_text(label) for term in ("why", "summary", "message", "cover letter")
        ):
            answer = await self.decision_maker.answer_application_question(label, job, self.profile)
            if answer:
                await field.fill(answer)
                return None

        if self.settings.manual_review_on_unknown:
            return f"Unable to map text field '{label}'."
        return None

    async def _find_primary_action(self):
        buttons = [
            self.page.locator('button[aria-label="Submit application"], button:has-text("Submit application"), button:has-text("Submit")').first,
            self.page.locator('button[aria-label="Review your application"], button:has-text("Review")').first,
            self.page.locator('button[aria-label="Continue to next step"], button:has-text("Next"), button:has-text("Continue")').first,
        ]
        for button in buttons:
            if await button.count() > 0 and await button.is_enabled():
                return button
        return None

    async def _success_visible(self) -> bool:
        selectors = (
            'text="Your application was sent"',
            'text="Application submitted"',
            'text="Application sent"',
        )
        for selector in selectors:
            locator = self.page.locator(selector).first
            if await locator.count() > 0 and await locator.is_visible():
                return True
        return False

    async def _collect_form_errors(self) -> list[str]:
        errors = await self.page.locator(
            ".artdeco-inline-feedback--error, [role='alert']"
        ).all_inner_texts()
        return [error.strip() for error in errors if error.strip()]

    async def _field_label(self, field) -> str:
        label = await field.evaluate(
            """
            (element) => {
                const byFor = element.id ? document.querySelector(`label[for="${element.id}"]`) : null;
                const closestLabel = element.closest("label");
                const closestGroup = element.closest("fieldset, div");
                const groupLabel = closestGroup ? closestGroup.querySelector("label") : null;
                return (
                    byFor?.innerText ||
                    closestLabel?.innerText ||
                    element.getAttribute("aria-label") ||
                    element.getAttribute("placeholder") ||
                    groupLabel?.innerText ||
                    ""
                ).trim();
            }
            """
        )
        return label or ""
