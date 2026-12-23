import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, guest_id_seq

LANGS = ("uz", "ru", "en")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class GuestService:
    """Buyers on the website have no Telegram login: one cookie = one guest user with a negative id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(self, token: str | None) -> User | None:
        if not token:
            return None
        return await self.session.scalar(select(User).where(User.web_token_hash == _hash(token)))

    async def get_or_create(self, token: str | None, language: str) -> tuple[User, str]:
        lang = language if language in LANGS else "uz"
        user = await self.find(token)
        if user is not None and token:
            user.language = lang
            return user, token
        token = secrets.token_urlsafe(32)
        number = await self.session.scalar(guest_id_seq.next_value())
        assert number is not None
        user = User(id=-number, first_name="Sayt mehmoni", language=lang, web_token_hash=_hash(token), source="site")
        self.session.add(user)
        await self.session.flush()
        return user, token
