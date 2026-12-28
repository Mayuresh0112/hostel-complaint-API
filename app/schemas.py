from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["connected", "unavailable"]


class ErrorResponse(BaseModel):
    detail: str


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50, examples=["student"])
    password: str = Field(..., min_length=1, max_length=100, examples=["student123"])

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username cannot be blank")
        return cleaned


class LoginResponse(BaseModel):
    id: int
    username: str
    role: str
    message: str = "Login successful"


class ComplaintCreate(BaseModel):
    student_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Full name of the student submitting the complaint",
        examples=["Rahul Sharma"],
    )
    room_number: str = Field(
        ...,
        min_length=1,
        max_length=20,
        description="Hostel room number",
        examples=["A-101"],
    )
    category: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Complaint category (e.g. Plumbing, Electrical, Wi-Fi, Cleaning)",
        examples=["Electrical"],
    )
    description: str = Field(
        ...,
        min_length=1,
        max_length=5000,
        description="Detailed description of the issue",
        examples=["Ceiling fan is not working since yesterday."],
    )

    @field_validator("student_name", "room_number", "category", "description")
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only")
        return cleaned


class ComplaintResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_name: str
    room_number: str
    category: str
    description: str
    status: str
    submitted_at: datetime


class ComplaintListResponse(BaseModel):
    count: int
    complaints: list[ComplaintResponse]
