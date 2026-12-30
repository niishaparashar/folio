from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken


class SimpleUser:
    def __init__(self, user_id, username):
        self.id = user_id
        self.username = username
        self.is_authenticated = True


class NoDBJWTAuthentication(JWTAuthentication):
    """Verify a signed access JWT locally without an auth database lookup."""
    def get_user(self, validated_token):
        try:
            user_id = int(validated_token['user_id'])
            username = validated_token['username']
            if user_id <= 0 or user_id > 2**31 - 1 or not isinstance(username, str) or not username or len(username) > 50:
                raise ValueError('Invalid user claims')
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidToken('Invalid user claims') from exc
        return SimpleUser(user_id, username)
