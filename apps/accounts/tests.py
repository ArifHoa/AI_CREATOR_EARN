import re
import smtplib
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.conf import settings
from django.test import override_settings
from django.core import mail

from allauth.account.models import EmailAddress

from apps.accounts.models import User


class AuthenticationAndDashboardTests(TestCase):
    def test_public_home_is_available(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, f"{reverse('account_login')}?next=/dashboard/")

    def test_authentication_pages_are_available(self):
        for route in (
            "account_login",
            "account_signup",
            "account_reset_password",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    @patch(
        "allauth.account.adapter.DefaultAccountAdapter.generate_email_verification_code",
        return_value="123456",
    )
    def test_registration_verifies_six_digit_code_then_redirects_to_login(
        self, _generate_email_verification_code
    ):
        response = self.client.post(
            reverse("account_signup"),
            {
                "email": "new-user@example.com",
                "username": "new-user",
                "password1": "Strong-Test-Password-123",
                "password2": "Strong-Test-Password-123",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            reverse("account_email_verification_sent"),
        )
        user = User.objects.get(email="new-user@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.platform_role, "")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("verification code", mail.outbox[0].body.lower())
        self.assertFalse(user.emailaddress_set.filter(verified=True).exists())
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirmation_page = self.client.get(response["Location"])
        self.assertContains(confirmation_page, 'autocomplete="one-time-code"')
        invalid_response = self.client.post(
            response["Location"],
            {"action": "verify", "code": "000000"},
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertFalse(user.emailaddress_set.filter(verified=True).exists())
        confirmation_response = self.client.post(
            response["Location"],
            {"action": "verify", "code": match.group(1)},
        )
        self.assertEqual(confirmation_response.status_code, 302)
        self.assertEqual(
            confirmation_response["Location"],
            reverse("account_login"),
        )
        self.assertTrue(user.emailaddress_set.filter(verified=True).exists())
        self.assertNotIn("_auth_user_id", self.client.session)

        username_login_response = self.client.post(
            reverse("account_login"),
            {
                "login": user.username,
                "password": "Strong-Test-Password-123",
            },
        )
        self.assertEqual(username_login_response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        login_response = self.client.post(
            reverse("account_login"),
            {
                "login": user.email,
                "password": "Strong-Test-Password-123",
            },
        )
        self.assertRedirects(login_response, reverse("dashboard"))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    @patch(
        "allauth.account.adapter.DefaultAccountAdapter.generate_password_reset_code",
        return_value="654321",
    )
    def test_password_reset_sends_email_for_registered_user(
        self, _generate_password_reset_code
    ):
        user = User.objects.create_user(
            username="reset-user",
            email="reset-user@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=True,
            primary=True,
        )
        response = self.client.post(
            reverse("account_reset_password"),
            {"email": user.email},
        )
        self.assertRedirects(
            response,
            reverse("account_confirm_password_reset_code"),
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(user.email, mail.outbox[0].to)
        self.assertIn("password reset code", mail.outbox[0].body.lower())
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)

        code_page = self.client.get(response["Location"])
        self.assertContains(code_page, 'autocomplete="one-time-code"')
        invalid_code_response = self.client.post(
            response["Location"],
            {"code": "000000"},
        )
        self.assertEqual(invalid_code_response.status_code, 200)

        confirmation_response = self.client.post(
            response["Location"],
            {"code": match.group(1)},
        )
        self.assertRedirects(
            confirmation_response,
            reverse("account_complete_password_reset"),
            fetch_redirect_response=False,
        )
        set_password_url = reverse("account_complete_password_reset")
        set_password_response = self.client.get(set_password_url)
        self.assertEqual(set_password_response.status_code, 200)
        self.assertContains(set_password_response, 'name="password1"')

        new_password = "New-Strong-Password-456"
        save_response = self.client.post(
            set_password_url,
            {"password1": new_password, "password2": new_password},
        )
        self.assertRedirects(
            save_response,
            reverse("account_password_reset_completed"),
        )
        user.refresh_from_db()
        self.assertTrue(user.check_password(new_password))
        self.assertFalse(user.check_password("Strong-Test-Password-123"))

        login_response = self.client.post(
            reverse("account_login"),
            {"login": user.email, "password": new_password},
        )
        self.assertRedirects(login_response, reverse("dashboard"))

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    @patch(
        "allauth.account.adapter.DefaultAccountAdapter.send_confirmation_mail",
        side_effect=smtplib.SMTPConnectError(421, b"Server busy"),
    )
    def test_signup_rolls_back_user_when_verification_email_cannot_be_sent(
        self, _send_confirmation_mail
    ):
        with self.assertLogs("apps.accounts.views", level="ERROR"):
            response = self.client.post(
                reverse("account_signup"),
                {
                    "email": "mail-failure@example.com",
                    "username": "mail-failure",
                    "password1": "Strong-Test-Password-123",
                    "password2": "Strong-Test-Password-123",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not send your verification code")
        self.assertFalse(User.objects.filter(email="mail-failure@example.com").exists())

    def test_account_password_is_stored_using_argon2(self):
        user = User.objects.create_user(
            username="hashed-user",
            email="hashed-user@example.com",
            password="Strong-Test-Password-123",
        )
        self.assertTrue(user.password.startswith("argon2$"))

    def test_verified_user_can_log_in_and_log_out(self):
        user = User.objects.create_user(
            username="login-user",
            email="login-user@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=True,
            primary=True,
        )
        response = self.client.post(
            reverse("account_login"),
            {
                "login": user.email,
                "password": "Strong-Test-Password-123",
            },
        )
        self.assertRedirects(response, reverse("dashboard"))
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(user.login_history.count(), 1)

        response = self.client.post(reverse("account_logout"))
        self.assertRedirects(response, reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unverified_email_cannot_log_in_when_username_matches_email(self):
        user = User.objects.create_user(
            username="unverified@example.com",
            email="unverified@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            verified=False,
            primary=True,
        )
        response = self.client.post(
            reverse("account_login"),
            {
                "login": user.email,
                "password": "Strong-Test-Password-123",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_mfa_setup_route_requires_authentication(self):
        response = self.client.get(reverse("mfa_index"))
        self.assertRedirects(
            response,
            f"{reverse('account_login')}?next={reverse('mfa_index')}",
        )

    def test_suspended_user_is_still_rejected_by_application_login_state(self):
        user = User.objects.create_user(
            username="suspended",
            email="suspended@example.com",
            password="Strong-Test-Password-123",
            is_suspended=True,
        )
        self.assertFalse(user.is_active)
        self.assertFalse(
            self.client.login(
                username="suspended",
                password="Strong-Test-Password-123",
            )
        )

    def test_public_application_pages_are_available(self):
        for route in (
            "about",
            "features",
            "problem_catalog",
            "how_it_works",
            "contact",
            "privacy",
            "terms",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)

    def test_contact_form_requires_complete_values(self):
        response = self.client.post(
            reverse("contact"),
            {"name": "", "email": "", "message": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please complete")

    def test_language_switch_saves_user_preference(self):
        user = User.objects.create_user(
            username="bengali",
            email="bengali@example.com",
            password="Strong-Test-Password-123",
        )
        self.client.force_login(user)
        response = self.client.post(
            reverse("set_language"),
            {"language": "bn", "next": "/dashboard/"},
        )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.preferred_language, "bn")
        self.assertEqual(
            self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value,
            "bn",
        )

    def test_user_language_preference_is_activated(self):
        user = User.objects.create_user(
            username="english",
            email="english@example.com",
            password="Strong-Test-Password-123",
            preferred_language="bn",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertContains(response, "ড্যাশবোর্ড")

    def test_profile_email_is_managed_through_verified_allauth_flow(self):
        user = User.objects.create_user(
            username="profile-user",
            email="profile-user@example.com",
            password="Strong-Test-Password-123",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "profile-user@example.com")
        self.assertContains(response, reverse("account_email"))
        self.assertNotIn("email", response.context["form"].fields)
        self.assertEqual(
            self.client.get(reverse("account_email")).status_code,
            200,
        )

    def test_platform_user_management_can_suspend_and_restore_accounts(self):
        administrator = User.objects.create_superuser(
            username="platform-admin",
            email="platform-admin@example.com",
            password="Strong-Test-Password-123",
        )
        member = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="Strong-Test-Password-123",
        )
        self.client.force_login(administrator)

        response = self.client.post(
            reverse("admin_users"),
            {"user": str(member.pk), "action": "suspend"},
        )
        self.assertRedirects(response, reverse("admin_users"))
        member.refresh_from_db()
        self.assertTrue(member.is_suspended)
        self.assertFalse(member.is_active)

        response = self.client.post(
            reverse("admin_users"),
            {"user": str(member.pk), "action": "restore"},
        )
        self.assertRedirects(response, reverse("admin_users"))
        member.refresh_from_db()
        self.assertFalse(member.is_suspended)
        self.assertTrue(member.is_active)

# Create your tests here.
