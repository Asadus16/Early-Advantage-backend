from fastapi import APIRouter, HTTPException

from app.api.deps import CurrentUser, DBSession
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.auth import AuthError, authenticate_user, register_user

router = APIRouter()


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(payload: RegisterRequest, db: DBSession) -> TokenResponse:
    try:
        _, token = await register_user(db, payload)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)

    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: DBSession) -> TokenResponse:
    try:
        _, token = await authenticate_user(db, payload.email, payload.password)
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)

    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserResponse)
async def get_current_user(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)
