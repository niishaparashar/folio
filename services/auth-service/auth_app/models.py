from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

class UserManager(BaseUserManager):
    def create_user(self, email, username, password=None):
        if not email:
            raise ValueError('Email is required')
        if not username:
            raise ValueError('Username is required')
        email =self.normalize_email(email)
        user= self.model(email=email, username=username)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, username, password):
        user= self.create_user(email,username, password)
        user.is_staff =True
        user.is_superuser =True
        user.save(using=self.db)
        return user

class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=50, unique=True)
    display_name = models.CharField(max_length=80, blank=True)
    bio = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects =UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']
    def __str__(self):
        return self.email
    

class Follow(models.Model):
    follower_id = models.IntegerField()
    follower_username = models.CharField(max_length=50)
    following_id = models.IntegerField()
    following_username = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['follower_id', 'following_id']
        indexes = [models.Index(fields=['following_id'], name='follow_following_idx')]

    def __str__(self):
        return f'{self.follower_username} follows {self.following_username}'


class Notification(models.Model):
    recipient_id = models.IntegerField()
    actor_id = models.IntegerField()
    actor_username = models.CharField(max_length=50)
    notification_type = models.CharField(max_length=20)
    post_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_comment_id = models.PositiveBigIntegerField(null=True, blank=True, unique=True)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['recipient_id', '-created_at'], name='auth_notice_recipient_idx'), models.Index(fields=['recipient_id', 'is_read'], name='auth_notice_read_idx')]

    def __str__(self):
        return self.message



class Avatar(models.Model):
    """A sanitized, public profile image. Kept separate from User queries."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, primary_key=True, related_name='avatar',
    )
    image = models.BinaryField(editable=False)
    updated_at = models.DateTimeField(auto_now=True)


class EmailOTPChallenge(models.Model):
    """One purpose-bound email challenge. No plaintext codes or email addresses."""

    id = models.UUIDField(primary_key=True, editable=False)
    purpose = models.CharField(max_length=12)
    email_digest = models.CharField(max_length=64)
    code_digest = models.CharField(max_length=64, editable=False)
    eligible = models.BooleanField(default=False)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    attempts_remaining = models.PositiveSmallIntegerField(default=5)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=['purpose', 'email_digest'], name='otp_email_purpose_idx'),
        ]


class EmailOTPRate(models.Model):
    """Persistent rate buckets, locked transactionally across workers."""

    key = models.CharField(max_length=64, primary_key=True)
    started_at = models.DateTimeField(db_index=True)
    count = models.PositiveIntegerField(default=0)
    last_at = models.DateTimeField(null=True, blank=True)


class OAuthIdentity(models.Model):
    """Stable provider subjects, never email addresses, identify linked accounts."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='oauth_identities')
    provider = models.CharField(max_length=12)
    subject = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['provider', 'subject'], name='oauth_unique_subject'),
            models.UniqueConstraint(fields=['user', 'provider'], name='oauth_one_per_provider'),
        ]


class OAuthAttempt(models.Model):
    """A short-lived, single-browser authorization attempt and one-use handoff."""
    browser_digest = models.CharField(max_length=64, primary_key=True)
    state_digest = models.CharField(max_length=64, unique=True)
    provider = models.CharField(max_length=12)
    stage = models.CharField(max_length=12, default='started')
    verifier = models.CharField(max_length=128)
    nonce = models.CharField(max_length=128)
    link_user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    subject = models.CharField(max_length=255, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    expires_at = models.DateTimeField(db_index=True)
