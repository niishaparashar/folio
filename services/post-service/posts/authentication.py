from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


class SimpleUser:
    def __init__(self, user_id, username):
        self.id = user_id
        self.username = username
        self.is_authenticated = True


class NoDBJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        header = self.get_header(request)
        if header is None:
            return None
        raw_token = self.get_raw_token(header)
        if raw_token is None:
            return None
        validated_token = self.get_validated_token(raw_token)
        return self.get_user(validated_token), validated_token

    def get_user(self, validated_token):
        try:
            user_id = int(validated_token['user_id'])
            username = validated_token['username']
            if user_id <= 0 or not isinstance(username, str) or not username or len(username) > 50:
                raise ValueError
            return SimpleUser(user_id, username)
        except (KeyError, TypeError, ValueError, OverflowError):
            raise InvalidToken('Invalid user identity in token')
