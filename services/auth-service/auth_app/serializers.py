from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers
from .models import User
from .avatar_views import avatar_url_for


class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.RegexField(
        r'\A[A-Za-z0-9_.-]+\Z', max_length=50,
        error_messages={'invalid': 'Use letters, numbers, dots, hyphens or underscores.'},
    )
    password = serializers.CharField(write_only=True, min_length=8, max_length=128, trim_whitespace=False)

    class Meta:
        model = User
        fields = ['id', 'email', 'username', 'password']

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is unavailable.')
        return value

    def validate(self, attrs):
        try:
            validate_password(attrs['password'], user=User(email=attrs['email'], username=attrs['username']))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return User.objects.create_user(**validated_data)
        except IntegrityError as exc:
            # A duplicate can win the race between validation and save.
            raise serializers.ValidationError('Email or username already in use.') from exc


class UserSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    bio = serializers.CharField(max_length=3000, allow_blank=True, allow_null=True, required=False)

    class Meta:
        model = User
        fields = ['id', 'email', 'username', 'display_name', 'bio', 'created_at', 'avatar_url']
        read_only_fields = ['id', 'email', 'username', 'created_at', 'avatar_url']

    def get_avatar_url(self, user):
        return avatar_url_for(user)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)

    def validate(self, data):
        email = data['email']
        # Preserve login support for existing accounts with mixed-case addresses.
        exact = User.objects.select_for_update().filter(email=email).values_list('email', flat=True).first()
        if not exact:
            matches = list(User.objects.select_for_update().filter(email__iexact=email).order_by('pk').values_list('email', flat=True)[:2])
            exact = matches[0] if len(matches) == 1 else email
        user = authenticate(username=exact, password=data['password'])
        if not user or not user.is_active:
            raise serializers.ValidationError('Invalid email or password')
        data['user'] = user
        return data


class InternalCommentNotificationSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    actor_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    post_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    comment_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    notification_type = serializers.ChoiceField(choices=['comment'])
