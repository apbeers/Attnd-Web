"""Sign-in, password reset and two-factor views (rate limited; see attnd/ratelimit.py and twofactor.py).
Passkey (WebAuthn) endpoints are in views_passkeys.py."""

from urllib.parse import urlencode

from attnd.permissions import signed_in
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import forms as auth_forms
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe

from attnd.links import qr_svg
from attnd.ratelimit import RateLimit, client_ip
from console import totp, twofactor, webauthn
from console.mail import email_enabled
from console.models import SignInSecurity, TwoFactorDevice

LOGIN_EMAIL = RateLimit('login_email')
LOGIN_IP = RateLimit('login_ip')
RESET_EMAIL = RateLimit('reset_email')
RESET_IP = RateLimit('reset_ip')
SIGNUP_IP = RateLimit('signup_ip')
OTP_USER = RateLimit('otp_user')
EMAIL_CODE_USER = RateLimit('email_code_user')
EMAIL_CONFIRM_USER = RateLimit('email_confirm_user')

PASSKEY_PROMPT = '_passkey_prompt'  # session: offer "Sign in faster with a passkey" after a password sign-in

# Same wording whether or not the email has an account.
LOGIN_LIMITED = 'Too many sign-in attempts. Please wait 15 minutes and try again, or reset your password.'
RESET_LIMITED = 'Too many reset requests. Please wait an hour and try again.'
SIGNUP_LIMITED = 'Too many sign-up attempts from your network. Please wait an hour and try again.'
OTP_LIMITED = 'Too many wrong codes. Please wait 15 minutes and try again.'
EMAIL_LIMITED = 'We’ve sent several codes already. Please wait 15 minutes, or use another way to sign in.'
CONFIRM_LIMITED = 'We’ve sent several codes already. Please wait 15 minutes and try again.'


def form_refused(request, reason=''):
    """Attnd's page for a form Django refused (settings.CSRF_FAILURE_VIEW), instead of Django's bare 403 page.
    Django itself logs the reason (django.security.csrf)."""
    return render(request, 'console/form_refused.html', {'site_url': settings.SITE_URL}, status=403)



class SignInView(auth_views.LoginView):
    """Django's LoginView, with failed attempts limited per email and per IP. Signed-in people go on to the console
    (sessions last until local midnight: never a sign-in prompt during one)."""

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated and twofactor.pending_step(request) is None:
            return redirect(self.get_success_url())
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.ip = client_ip(request)
        self.email = request.POST.get('username', '').strip()
        if LOGIN_IP.exceeded(self.ip) or (self.email and LOGIN_EMAIL.exceeded(self.email)):
            context = self.get_context_data(form=self.get_form_class()(request), rate_limited=LOGIN_LIMITED)
            return self.render_to_response(context, status=429)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        LOGIN_IP.hit(self.ip)
        if self.email:
            LOGIN_EMAIL.hit(self.email)
        return super().form_invalid(form)

    def form_valid(self, form):
        LOGIN_EMAIL.reset(self.email)
        response = super().form_valid(form)
        user = form.get_user()
        if not twofactor.has_passkeys(user) and not twofactor.security(user).passkey_prompt_dismissed:
            self.request.session[PASSKEY_PROMPT] = True  # shown once in the console (context processor)
        return response


class BrandedPasswordResetForm(auth_forms.PasswordResetForm):
    """Django's reset form; the email goes through console.mail (the branded template, the email log)."""

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        from django.template import loader

        from console import mail
        subject = ''.join(loader.render_to_string(subject_template_name, context).splitlines())
        url = f'{context["protocol"]}://{context["domain"]}' + reverse(
            'password_reset_confirm', kwargs={'uidb64': context['uid'], 'token': context['token']})
        mail.send('password_reset', [to_email], subject, heading='Reset your password',
                  paragraphs=[f'Someone asked to reset the password for the Attnd account {context["email"]}.',
                              'Choose a new password here (the link works once, for 3 days):'],
                  button={'label': 'Choose a new password', 'url': url},
                  after=['If it wasn’t you, ignore this email; your password stays the same.'],
                  from_email=from_email, fail_silently=False)


class ResetPasswordView(auth_views.PasswordResetView):
    """Django's PasswordResetView, with requests limited per email and per IP."""
    form_class = BrandedPasswordResetForm

    def form_valid(self, form):
        ip, email = client_ip(self.request), form.cleaned_data['email']
        if RESET_IP.exceeded(ip) or RESET_EMAIL.exceeded(email):
            return self.render_to_response(self.get_context_data(form=form, rate_limited=RESET_LIMITED), status=429)
        RESET_IP.hit(ip)
        RESET_EMAIL.hit(email)
        return super().form_valid(form)


def signup_limited(request) -> bool:
    """Counts one signup attempt from this IP; True when over the limit (the caller answers 429)."""
    ip = client_ip(request)
    if SIGNUP_IP.exceeded(ip):
        return True
    SIGNUP_IP.hit(ip)
    return False


def admin_login(request):
    """The admin's own login page would skip the rate limits; use the site's sign-in instead."""
    if request.user.is_authenticated:  # signed in but not staff: the admin isn't for you
        return redirect('console:dashboard')
    return redirect(reverse('login') + '?' + urlencode({'next': request.GET.get('next') or reverse('admin:index')}))


def _next_url(request, target: str | None = None) -> str:
    """`target` (or the request's `next`) if it is a safe URL on this site, else the console."""
    if target is None:
        target = request.POST.get('next') or request.GET.get('next') or ''
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return target
    return settings.LOGIN_REDIRECT_URL


def _with_next(name: str, next_url: str) -> str:
    return reverse(name) + '?' + urlencode({'next': next_url})


@signed_in
def two_factor_verify(request):
    """Second sign-in step after the password: a passkey (JavaScript, views_passkeys), or a code from the
    authenticator app, an emailed code, or a recovery code (this form)."""
    user = request.user
    next_url = _next_url(request)
    step = twofactor.pending_step(request)
    if step == 'setup':
        return redirect(_with_next('two_factor_setup', next_url))
    if step is None:
        return redirect(next_url)
    email_on = twofactor.email_codes_on(user)
    error, status, email_sent = None, 200, False
    if request.method == 'POST' and request.POST.get('action') == 'send_email':
        if not email_on:
            return redirect(_with_next('two_factor_verify', next_url))
        if EMAIL_CODE_USER.exceeded(user.pk):
            error, status = EMAIL_LIMITED, 429
        else:
            EMAIL_CODE_USER.hit(user.pk)
            twofactor.send_email_code(user)
            email_sent = True
    elif request.method == 'POST':
        if OTP_USER.exceeded(user.pk):
            error, status = OTP_LIMITED, 429
        else:
            used = twofactor.check_code(user, request.POST.get('code', ''))
            if used:
                OTP_USER.reset(user.pk)
                twofactor.mark_verified(request)
                if used == 'recovery':
                    left = twofactor.recovery_codes_left(user)
                    messages.warning(request, f'You used a recovery code; {left} left. '
                                              'You can make new ones on your Account page.')
                return redirect(next_url)
            OTP_USER.hit(user.pk)
            error = 'That code didn’t work. Check it and try again, or use a recovery code.'
    has_totp = twofactor.confirmed_device(user) is not None
    has_recovery = twofactor.recovery_codes_left(user) > 0
    kinds = [kind for kind, on in (('the 6-digit code from your authenticator app', has_totp),
                                   ('the code we email you', email_on),
                                   ('one of your recovery codes', has_recovery)) if on]
    code_help = ''
    if kinds:
        code_help = 'Enter ' + (kinds[0] if len(kinds) == 1 else ', '.join(kinds[:-1]) + ' or ' + kinds[-1]) + '.'
    return render(request, 'console/two_factor_verify.html', {
        'code_help': code_help,
        'next': next_url, 'error': error, 'email_sent': email_sent,
        'has_passkeys': twofactor.has_passkeys(user), 'has_totp': has_totp, 'email_on': email_on,
        'email_minutes': twofactor.EMAIL_CODE_MINUTES,
    }, status=status)


def _qr_svg(text: str) -> str:
    return qr_svg(text, box_size=8)


@signed_in
def two_factor_setup(request):
    """Add a strong sign-in method. Staff without one are sent here until they've done it: a passkey first
    (JavaScript, views_passkeys), or an authenticator app (open the setup link, scan the QR code or type
    the key, confirm with a code). No recovery codes here: they are optional, from the Account page."""
    next_url = _next_url(request)
    pending = twofactor.pending_step(request)
    if pending == 'verify':
        return redirect(_with_next('two_factor_verify', next_url))
    if pending is None:  # adding one from the Account page (not staff enrollment): a recent sign-in first
        from console import recent_auth
        if (response := recent_auth.require(request, reverse('console:account'))) is not None:
            return response
    existing = TwoFactorDevice.objects.filter(user=request.user).first()
    if existing is not None and existing.confirmed:
        messages.info(request, 'Your authenticator app is already set up.')
        return redirect('console:account')
    device = existing or twofactor.start_setup(request.user)
    error, status = None, 200
    if request.method == 'POST':
        if OTP_USER.exceeded(request.user.pk):
            error, status = OTP_LIMITED, 429
        elif twofactor.confirm_setup(device, request.POST.get('code', '')):
            OTP_USER.reset(request.user.pk)
            twofactor.mark_verified(request)
            messages.success(request, 'Your authenticator app is on: after your password, enter the code it shows.')
            return redirect(next_url)
        else:
            OTP_USER.hit(request.user.pk)
            error = 'That code didn’t match. Enter the 6-digit code your app shows now.'
    account = request.user.email or request.user.username
    uri = totp.provisioning_uri(device.secret, account, settings.TWO_FACTOR_ISSUER)
    required = twofactor.is_required(request.user) and not twofactor.strong_methods(request.user)
    return render(request, 'console/two_factor_setup.html', {
        'next': next_url, 'error': error, 'otpauth_uri': uri, 'qr_svg': mark_safe(_qr_svg(uri)),
        'secret_groups': ' '.join(device.secret[i:i + 4] for i in range(0, len(device.secret), 4)),
        'required': required, 'offer_passkey': required,
        'passkey_name': webauthn.default_name(request.META.get('HTTP_USER_AGENT', '')),
    }, status=status)


def account_two_factor_action(request):
    """Account page actions for the authenticator app, emailed codes and recovery codes.
    Returns (recovery codes to show or None, response or None). Recovery codes ("Set up recovery codes" /
    "New recovery codes", action 2fa_codes) need a second factor and a fresh check: a code from the
    authenticator app or the account's password."""
    user = request.user
    action = request.POST.get('action')
    device = twofactor.confirmed_device(user)
    back = redirect('console:account')

    if action == 'email_codes_on':
        if twofactor.is_required(user):
            messages.error(request, 'Admin accounts use a passkey or an authenticator app instead.')
        elif not email_enabled() or not user.email:
            messages.error(request, 'Email isn’t set up on this server, so emailed codes are not available.')
        else:
            row = twofactor.security(user)
            row.email_codes_enabled = True
            row.save(update_fields=['email_codes_enabled'])
            twofactor.mark_verified(request)  # this session was fully signed in; keep it that way
            messages.success(request, 'Emailed codes are on: after your password, we’ll email you a code.')
        return None, back
    if action == 'email_codes_off':
        SignInSecurity.objects.filter(user=user).update(
            email_codes_enabled=False, email_code_hash='', email_code_expires_at=None)
        twofactor.after_factor_removed(user)
        messages.success(request, 'Emailed codes are off.')
        return None, back

    if OTP_USER.exceeded(user.pk):
        messages.error(request, OTP_LIMITED)
        return None, back
    if action == '2fa_codes':
        if not twofactor.has_second_factor(user):
            return None, back
        password = request.POST.get('password', '')
        ok = (twofactor.check_code(user, request.POST.get('code', ''), allow_recovery=False) is not None
              or (password and user.check_password(password)))
        if not ok:
            OTP_USER.hit(user.pk)
            messages.error(request, 'That didn’t work.')
            return None, back
        OTP_USER.reset(user.pk)
        return twofactor.new_recovery_codes(user), None
    if action == '2fa_disable':
        if device is None:
            return None, back
        if twofactor.is_required(user) and not twofactor.has_passkeys(user):
            messages.error(request, 'Admin accounts need a passkey or an authenticator app. '
                                    'Add a passkey before turning the authenticator app off.')
            return None, back
        if twofactor.check_totp(device, request.POST.get('code', '')) or \
                twofactor.use_recovery_code(user, request.POST.get('code', '')):
            OTP_USER.reset(user.pk)
            device.delete()
            twofactor.after_factor_removed(user)
            messages.success(request, 'The authenticator app is off.')
            return None, back
        OTP_USER.hit(user.pk)
        messages.error(request, 'That code didn’t work.')
    return None, back


@signed_in
def confirm_identity(request):
    """Confirm it's you (console/recent_auth.py): a passkey (JavaScript, mode "reauth"), or the password plus the
    second step's code where the account has one. Rate limited like sign-in (per email and IP) and the codes like
    the second step (per account). Success records the time and goes back to `next`."""
    from console import recent_auth
    user = request.user
    next_url = _next_url(request)
    step = twofactor.pending_step(request)
    if step is not None:
        return redirect(_with_next('two_factor_verify' if step == 'verify' else 'two_factor_setup', next_url))
    email_on = twofactor.email_codes_on(user)
    has_totp = twofactor.confirmed_device(user) is not None
    needs_code = twofactor.has_second_factor(user) and (has_totp or email_on or twofactor.recovery_codes_left(user))
    error, status, email_sent = None, 200, False
    ip, email = client_ip(request), user.email or user.username
    if request.method == 'POST' and request.POST.get('action') == 'send_email':
        if email_on and not EMAIL_CODE_USER.exceeded(user.pk):
            EMAIL_CODE_USER.hit(user.pk)
            twofactor.send_email_code(user)
            email_sent = True
        elif email_on:
            error, status = EMAIL_LIMITED, 429
    elif request.method == 'POST':
        if LOGIN_IP.exceeded(ip) or LOGIN_EMAIL.exceeded(email) or (needs_code and OTP_USER.exceeded(user.pk)):
            error, status = LOGIN_LIMITED, 429
        elif not user.check_password(request.POST.get('password', '')):
            LOGIN_IP.hit(ip)
            LOGIN_EMAIL.hit(email)
            error = 'That password isn’t right.'
        elif needs_code and not twofactor.check_code(user, request.POST.get('code', '')):
            OTP_USER.hit(user.pk)
            error = 'That code didn’t work. Check it and try again.'
        else:
            LOGIN_EMAIL.reset(email)
            if needs_code:
                OTP_USER.reset(user.pk)
            recent_auth.mark(request)
            return redirect(next_url)
    kinds = [kind for kind, on in (('the 6-digit code from your authenticator app', has_totp),
                                   ('the code we email you', email_on),
                                   ('a recovery code', twofactor.recovery_codes_left(user) > 0)) if on]
    return render(request, 'console/confirm_identity.html', {
        'next': next_url, 'error': error, 'email_sent': email_sent, 'needs_code': needs_code,
        'code_help': ('Then enter ' + ' or '.join(kinds) + '.') if kinds else '',
        'has_passkeys': twofactor.has_passkeys(user), 'email_on': email_on,
        'email_minutes': twofactor.EMAIL_CODE_MINUTES, 'window_minutes': recent_auth.WINDOW // 60,
    }, status=status)


# ---------------------------------------------------------------------------
# Check your email (console/email_confirm.py)
# ---------------------------------------------------------------------------

def send_confirm_code(request, user) -> str:
    """Email a confirmation code, limited per account. Returns '' when sent, else what to tell the person."""
    from console import email_confirm
    if EMAIL_CONFIRM_USER.exceeded(user.pk):
        return CONFIRM_LIMITED
    EMAIL_CONFIRM_USER.hit(user.pk)
    try:
        email_confirm.send_code(user)
    except Exception:  # mail.send logged the failure (mail.sent); the page offers "Email me a new code"
        import logging
        logging.getLogger(__name__).warning('Confirmation code could not be sent', exc_info=True)
        return 'We couldn’t send the code just now. Wait a minute, then choose “Email me a new code”.'
    return ''


@signed_in
def confirm_email(request):
    """Check your email: the 6-digit code that confirms a new account's email (sign-up) or a new address (Account
    page). A new account waits here (TwoFactorMiddleware sends it back) and can resend, use another address or sign
    out; nothing is attached to its email until it confirms."""
    from console import email_confirm
    from console.accounts import email_in_use, normalize_email
    from console.signups import may_sign_up
    user = request.user
    next_url = _next_url(request)
    step = twofactor.pending_step(request)
    if step is not None:
        return redirect(_with_next('two_factor_verify' if step == 'verify' else 'two_factor_setup', next_url))
    new_account = not email_confirm.is_confirmed(user)
    verifying = email_confirm.verifying_current(user)
    address = email_confirm.address_to_confirm(user)
    if not address:
        return redirect(next_url)
    error, status, notice = None, 200, None
    action = request.POST.get('action') if request.method == 'POST' else None
    if action == 'resend':
        error = send_confirm_code(request, user) or None
        status = 429 if error == CONFIRM_LIMITED else 200
        notice = None if error else f'We sent a new code to {address}.'
    elif action == 'change_email' and new_account:
        new = normalize_email(request.POST.get('email', ''))
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email
        try:
            validate_email(new)
        except ValidationError:  # Not logged: the person's typo; shown on the page
            error = 'Enter a full email address, like name@example.com.'
        if error is None and new == normalize_email(user.email):
            error = 'That’s the address we already sent the code to.'
        elif error is None and (email_in_use(new, exclude=user) or not may_sign_up(new)):
            error = 'You can’t use that email for a new account. Try another one, or sign in instead.'
        elif error is None and EMAIL_CONFIRM_USER.exceeded(user.pk):
            error, status = CONFIRM_LIMITED, 429
        elif error is None:
            EMAIL_CONFIRM_USER.hit(user.pk)
            try:
                address = email_confirm.change_unconfirmed_email(user, new)
                notice = f'We sent a code to {address}.'
            except Exception:  # mail.send logged it; the address changed, so "Email me a new code" retries
                import logging
                logging.getLogger(__name__).warning('Confirmation code could not be sent', exc_info=True)
                address = user.email
                error = 'We couldn’t send the code just now. Wait a minute, then choose “Email me a new code”.'
    elif request.method == 'POST':
        if OTP_USER.exceeded(user.pk):
            error, status = OTP_LIMITED, 429
        else:
            confirmed = email_confirm.check_code(user, request.POST.get('code', ''))
            if confirmed:
                OTP_USER.reset(user.pk)
                try:
                    joined = email_confirm.complete(user, confirmed)
                except email_confirm.AddressTaken:  # Not logged: someone else took the address first; we tell them
                    messages.error(request, f'Another account started using {confirmed} first, so your email '
                                            f'stays {user.email}.')
                    return redirect(next_url)
                request.session[email_confirm.SESSION_KEY] = str(user.pk)
                said = ('Thanks, your email is confirmed.' if new_account
                        else f'Thanks, {user.email} is verified.' if verifying else f'You now sign in with {user.email}.')
                if joined:
                    names = ', '.join(e.name for e in joined[:3]) + (' and more' if len(joined) > 3 else '')
                    said += f' You’re now on the team for {names}.'
                messages.success(request, said)
                return redirect(next_url)
            OTP_USER.hit(user.pk)
            error = 'That code didn’t work. Check the latest email from us and try again, or get a new code.'
    from console.mail import email_enabled
    return render(request, 'console/confirm_email.html', {
        'next': next_url, 'error': error, 'notice': notice, 'address': address, 'new_account': new_account,
        'verifying': verifying,
        'code_minutes': email_confirm.CODE_MINUTES,
        'dev_console_mail': settings.DEBUG and not email_enabled(),
    }, status=status)
