from django.contrib.auth.models import User
from django.db import models

from events.models import Event


class Order(models.Model):
    order_date = models.DateTimeField(auto_now_add=True)
    order_id = models.CharField(max_length=256)
    # Legacy v1 in-app purchase (2019 builds); kept for the record. SET_NULL: DO_NOTHING made deleting the event
    # fail on the foreign key (docs/archive/db-review.md §3).
    event = models.OneToOneField(Event, on_delete=models.SET_NULL, null=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    refunded = models.BooleanField(default=False)

    def __str__(self):
        return f'{self.event.name} - {self.user.username}'


class TwoFactorDevice(models.Model):
    """An authenticator app (TOTP, RFC 6238) for one account. See console/twofactor.py.

    The secret is stored as base32 text, not encrypted: encrypting it at rest would need a third-party
    crypto library, and a key kept next to it (env) would add little. Database access alone isn't enough
    to sign in (the password is still needed), and `reset_2fa` / deleting this row recovers a lockout.
    Recovery codes live on SignInSecurity (they work with every second factor).
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='two_factor')
    secret = models.CharField(max_length=64)
    confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_used_step = models.BigIntegerField(null=True, blank=True)  # TOTP time step last accepted
    last_used_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'2FA for {self.user.email or self.user.username}{"" if self.confirmed else " (not confirmed)"}'


class SignInSecurity(models.Model):
    """Per-account sign-in settings that aren't tied to one method (console/twofactor.py, passkeys.py):
    the WebAuthn user handle, recovery codes, emailed codes and the "add a passkey" prompt.

    - `user_handle`: random 32 bytes (base64url) given to authenticators as WebAuthn user.id; a passkey
      sign-in finds the account by it. Not the database id or the email, which the authenticator would store.
    - `recovery_codes`: SHA-256 hex of each unused recovery code (they are random, so a plain hash is
      enough). Optional, made from the Account page; they work with any second factor.
    - Emailed codes: only an HMAC (keyed with SECRET_KEY) of the current 6-digit code and its expiry;
      a new code replaces the old one, and a used code is cleared.
    - Email confirmation: the same for the code that confirms a new account's email or a new address
      (console/email_confirm.py).
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='sign_in_security')
    user_handle = models.CharField(max_length=64, unique=True)
    recovery_codes = models.JSONField(default=list, blank=True)
    email_codes_enabled = models.BooleanField(default=False)
    email_code_hash = models.CharField(max_length=64, blank=True)
    email_code_expires_at = models.DateTimeField(null=True, blank=True)
    passkey_prompt_dismissed = models.BooleanField(default=False)
    # Browsers this account has signed in from (SHA-256 of their long-lived attnd_device cookie, newest last, ≤ 30):
    # a sign-in from any other one emails "New sign-in to Attnd" (console/user_sessions.py).
    known_devices = models.JSONField(default=list, blank=True)
    # Confirming the email address (console/email_confirm.py). `email_unconfirmed`: a new account made by sign-up whose
    # email hasn't been confirmed yet (nothing is attached to it until then). `pending_email`: a new address asked for
    # on the Account page, waiting for its code (the old one keeps working). The code is stored like the emailed
    # sign-in code: an HMAC of code + address, its expiry, single use.
    email_unconfirmed = models.BooleanField(default=False)
    email_confirmed_at = models.DateTimeField(null=True, blank=True)
    pending_email = models.EmailField(blank=True)
    confirm_code_hash = models.CharField(max_length=64, blank=True)
    confirm_code_expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'sign-in settings'
        verbose_name_plural = 'sign-in settings'

    def __str__(self):
        return f'Sign-in settings for {self.user.email or self.user.username}'


class Passkey(models.Model):
    """A WebAuthn credential (passkey) of one account, verified by console/webauthn.py.

    `public_key` is the COSE_Key exactly as the authenticator sent it. `sign_count` is the last signature
    counter (0 for most synced passkeys, which don't count). `backup_eligible` / `backed_up` are the BE/BS
    flags: a backed-up passkey is synced (iCloud Keychain, Google Password Manager …), so losing one device
    doesn't lose it.
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='passkeys')
    credential_id = models.CharField(max_length=1400, unique=True)  # base64url, up to 1023 bytes
    public_key = models.BinaryField()
    sign_count = models.BigIntegerField(default=0)
    transports = models.JSONField(default=list, blank=True)
    aaguid = models.CharField(max_length=32, blank=True)
    name = models.CharField(max_length=64)
    backup_eligible = models.BooleanField(default=False)
    backed_up = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'Passkey “{self.name}” for {self.user.email or self.user.username}'


class UndoEntry(models.Model):
    """One change someone made (a Save, a delete, an Ask Attnd step), recorded row by row so exactly that change can
    be undone for 24 hours without touching other people's later edits (console/undo.py).

    operations = [{model, pk, op: create|update|delete, before: serialized row | None, after: {field: value},
    fields: [changed field names], related: {...}}], in the order they happened."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='undo_entries', db_index=False)  # db_review §4
    event = models.ForeignKey(Event, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    label = models.CharField(max_length=300)
    operations = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    # The entry this one reverses (an undo is recorded too, so it can be redone).
    reverses = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', '-created_at'])]

    def __str__(self):
        return f'Undo {self.pk}: {self.label[:60]}'


class HistoryRecord(models.Model):
    """What Attnd adds to one `django.contrib.admin.models.LogEntry` (the history of everything, the Django way;
    console/history.py): the event it belongs to (also after the row is deleted), how it was made (console, Ask Attnd,
    a chat card, an MCP client's model or an MCP App card (agent/gate.py), an undo), the values before → after where
    the Undo capture had them, and the UndoEntry that can still reverse it. The LogEntry itself is the record (the
    admin's History pages show it)."""
    VIA_CONSOLE, VIA_AGENT, VIA_CHAT, VIA_UNDO = '', 'ask_attnd', 'chat', 'undo'
    VIA_MCP, VIA_MCP_CARD = 'mcp', 'mcp_card'
    VIA_CHOICES = [(VIA_CONSOLE, 'Console'), (VIA_AGENT, 'Ask Attnd'), (VIA_CHAT, 'Ask Attnd chat card'),
                   (VIA_UNDO, 'Undo'), (VIA_MCP, 'MCP client'), (VIA_MCP_CARD, 'MCP App card')]

    log_entry = models.OneToOneField('admin.LogEntry', on_delete=models.CASCADE, related_name='attnd')
    event_id = models.IntegerField(null=True, blank=True, db_index=True)  # kept when the event or row is deleted
    via = models.CharField(max_length=16, blank=True, choices=VIA_CHOICES)
    values = models.JSONField(default=dict, blank=True)  # {field: [before, after]} (text trimmed)
    undo = models.ForeignKey('UndoEntry', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'History {self.log_entry_id} ({self.via or "console"})'


def chat_default_on():
    """New accounts (and saved preferences that never touched the switch) open the console in the full-screen chat
    (owner, Nov 21, 2026). CHAT_DEFAULT_ON: on everywhere; the test settings turn it off so page tests see pages."""
    from django.conf import settings
    return bool(getattr(settings, 'CHAT_DEFAULT_ON', True))


class ConsolePreference(models.Model):
    """Per-person console choices (owner, Nov 21, 2026): "Chat as my default view" opens signed-in landings
    (/console/, an event's overview) in Ask Attnd's full-screen chat instead of the page."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='console_preference')
    chat_default = models.BooleanField(default=chat_default_on)  # on by default since Nov 21, 2026 (settings)
    # The floating Ask Attnd panel (wide screens) as the person last left it: open or closed (Dec 10, 2026, owner: "once
    # someone closes that chat bot, it needs to stay closed"). The launcher, ×, Esc, Ctrl/⌘+K and Add with AI set it
    # (console:chat_state); every page then draws the panel that way. The full-screen chat's own remembered state is
    # chat_default: entering it by hand turns it on, Exit turns it off.
    chat_panel_open = models.BooleanField(default=False)
    # Stage I16: which organizer emails this person wants ({kind: bool}, console/organizer_mail.KINDS; all on).
    notify = models.JSONField(default=dict, blank=True)
    # Stage I17: the first-run walkthrough was finished or skipped (shown once).
    walkthrough_done = models.BooleanField(default=False)
    # What Ask Attnd should remember for this person (stage I11): [{id, text, event_id (or null = every event),
    # created}], ≤ 30, learned from corrections ("always call it Main Stage"); shown and removable in Account.
    agent_notes = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    MAX_NOTES = 30

    @classmethod
    def notes_for(cls, user, event_id=None):
        pref = cls.objects.filter(user=user).first()
        notes = pref.agent_notes if pref else []
        return [n for n in notes if n.get('event_id') in (None, event_id)]

    @classmethod
    def remember(cls, user, text, event_id=None):
        import uuid

        from django.utils import timezone
        pref, _ = cls.objects.get_or_create(user=user)
        text = ' '.join(str(text).split())[:300]
        notes = [n for n in pref.agent_notes if n.get('text', '').lower() != text.lower()]
        notes.append({'id': uuid.uuid4().hex[:12], 'text': text, 'event_id': event_id,
                      'created': timezone.now().isoformat()})
        pref.agent_notes = notes[-cls.MAX_NOTES:]
        pref.save(update_fields=['agent_notes', 'updated_at'])
        return pref.agent_notes[-1]

    @classmethod
    def forget(cls, user, note_id):
        pref = cls.objects.filter(user=user).first()
        if pref is not None:
            pref.agent_notes = [n for n in pref.agent_notes if n.get('id') != note_id]
            pref.save(update_fields=['agent_notes', 'updated_at'])

    def __str__(self):
        return f'{self.user_id}: chat {"on" if self.chat_default else "off"}'

    @classmethod
    def chat_first(cls, user):
        """Does a landing open on the chat? "Chat as my default view": one setting on every screen (Nov 22, 2026: the
        phones' own setting, picked by user agent, was merged into it; screens differ by width, client-side only)."""
        if not getattr(user, 'is_authenticated', False):
            return False
        return cls._prefs(user)[0]

    @classmethod
    def panel_open(cls, user):
        """Was the floating panel left open (drawn open on the next page)?"""
        return bool(getattr(user, 'is_authenticated', False)) and cls._prefs(user)[2]

    @classmethod
    def _prefs(cls, user):
        """(chat_default, walkthrough_done, chat_panel_open), one query per request (cached on the user object)."""
        cached = getattr(user, '_chat_prefs', None)
        if cached is None:
            row = cls.objects.filter(user=user).values_list('chat_default', 'walkthrough_done', 'chat_panel_open').first()
            cached = row or (chat_default_on(), False, False)  # chat as the default view since Nov 21, 2026
            user._chat_prefs = cached
        return cached

    @classmethod
    def walkthrough_pending(cls, user):
        return bool(getattr(user, 'is_authenticated', False)) and not cls._prefs(user)[1]


class UserSession(models.Model):
    """One signed-in browser of an account (console/user_sessions.py): Account → "Signed in on other devices" lists
    them and signs them out. Linked to Django's session by key (updated when the key changes after the second step);
    rows of ended sessions are purged by run_scheduled_tasks."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sign_in_sessions')
    session_key = models.CharField(max_length=40, db_index=True)
    device = models.CharField(max_length=64, blank=True, help_text='SHA-256 of the browser\'s attnd_device cookie')
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_active = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-last_active']

    def __str__(self):
        return f'{self.user} · {self.user_agent[:40]}'
