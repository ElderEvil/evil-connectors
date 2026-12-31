from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.api.deps import CurrentUser, SessionDep
from app.modules.tokens.schemas import IssuedToken, TokenCreate, TokenPublic
from app.modules.tokens.service import TokenService

router = APIRouter(prefix="/tokens", tags=["tokens"])


def service(session: SessionDep, user: CurrentUser, response: Response) -> TokenService:
    response.headers["Cache-Control"] = "no-store"
    return TokenService(session, user.id)


Tokens = Annotated[TokenService, Depends(service)]


@router.get("/")
def list_tokens(tokens: Tokens) -> list[TokenPublic]:
    return tokens.all()


@router.post("/", status_code=201)
def create_token(tokens: Tokens, body: TokenCreate) -> IssuedToken:
    return tokens.issue(body)


@router.delete("/{token_id}", status_code=204)
def revoke_token(tokens: Tokens, token_id: UUID) -> None:
    tokens.revoke(token_id)
