from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pymysql.connections import Connection

from app.database import get_db
from app.schemas import (
    ComplaintCreate,
    ComplaintListResponse,
    ComplaintResponse,
    ErrorResponse,
)

router = APIRouter(prefix="/complaints", tags=["Student Portal - Complaints"])


@router.post(
    "",
    response_model=ComplaintResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        503: {"model": ErrorResponse, "description": "Database temporarily unavailable"},
    },
    summary="Submit a complaint",
    description=(
        "Creates a new hostel complaint in the shared `complaints` table. "
        "Status defaults to `'Pending'` on the server."
    ),
)
def create_complaint(
    payload: ComplaintCreate,
    conn: Connection = Depends(get_db),
) -> ComplaintResponse:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO complaints (student_name, room_number, category, description)
            VALUES (%s, %s, %s, %s)
            """,
            (
                payload.student_name,
                payload.room_number,
                payload.category,
                payload.description,
            ),
        )
        new_id = cursor.lastrowid

        cursor.execute(
            """
            SELECT id, student_name, room_number, category, description, status, submitted_at
            FROM complaints
            WHERE id = %s
            LIMIT 1
            """,
            (new_id,),
        )
        row = cursor.fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve the created complaint",
        )

    return ComplaintResponse(**row)


@router.get(
    "",
    response_model=ComplaintListResponse,
    responses={
        503: {"model": ErrorResponse, "description": "Database temporarily unavailable"},
    },
    summary="Track complaints by name and room number",
    description=(
        "Returns all complaints matching the student's name and room number "
        "(trimmed, case-insensitive), ordered newest first."
    ),
)
def track_complaints(
    student_name: str = Query(
        ...,
        min_length=1,
        max_length=100,
        description="Name entered when submitting the complaint",
    ),
    room_number: str = Query(
        ...,
        min_length=1,
        max_length=20,
        description="Room number entered when submitting the complaint",
    ),
    conn: Connection = Depends(get_db),
) -> ComplaintListResponse:
    cleaned_name = student_name.strip()
    cleaned_room = room_number.strip()
    if not cleaned_name or not cleaned_room:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="student_name and room_number cannot be blank",
        )

    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, student_name, room_number, category, description, status, submitted_at
            FROM complaints
            WHERE LOWER(TRIM(student_name)) = LOWER(%s)
              AND LOWER(TRIM(room_number)) = LOWER(%s)
            ORDER BY submitted_at DESC, id DESC
            """,
            (cleaned_name, cleaned_room),
        )
        rows = cursor.fetchall()

    complaints = [ComplaintResponse(**row) for row in rows]
    return ComplaintListResponse(count=len(complaints), complaints=complaints)


@router.get(
    "/{complaint_id}",
    response_model=ComplaintResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Complaint not found"},
        503: {"model": ErrorResponse, "description": "Database temporarily unavailable"},
    },
    summary="Track a single complaint by ID",
    description="Returns details and current status for a single complaint ID.",
)
def get_complaint_by_id(
    complaint_id: int = Path(..., gt=0, description="Complaint ID"),
    conn: Connection = Depends(get_db),
) -> ComplaintResponse:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, student_name, room_number, category, description, status, submitted_at
            FROM complaints
            WHERE id = %s
            LIMIT 1
            """,
            (complaint_id,),
        )
        row = cursor.fetchone()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found",
        )

    return ComplaintResponse(**row)
