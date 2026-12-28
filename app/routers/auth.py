import hmac

from fastapi import APIRouter, Depends, HTTPException, status
from pymysql.connections import Connection

from app.database import get_db
from app.schemas import ErrorResponse, LoginRequest, LoginResponse

router = APIRouter(prefix="/auth", tags=["Student Auth"])


@router.post(
    "/login",
    response_model=LoginResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Invalid username or password"},
        403: {"model": ErrorResponse, "description": "Account is not a student account"},
    },
    summary="Student login",
    description=(
        "Verifies student credentials against the existing `users` table "
        "used by the Tkinter application. Compatible with existing plaintext records."
    ),
)
def student_login(
    payload: LoginRequest,
    conn: Connection = Depends(get_db),
) -> LoginResponse:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, username, password, role
            FROM users
            WHERE username = %s
            LIMIT 1
            """,
            (payload.username,),
        )
        user = cursor.fetchone()

    stored_password = user["password"] if user and user.get("password") is not None else ""
    if not user or not hmac.compare_digest(
        stored_password.encode("utf-8"), payload.password.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    if user.get("role") != "student":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is for student portal accounts only",
        )

    return LoginResponse(
        id=user["id"],
        username=user["username"],
        role=user["role"],
    )
