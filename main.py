from datetime import datetime, timezone

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, joinedload

from database import Base, engine, get_db
from models import Classroom, Student
from schemas import (
    StudentCreate,
    StudentUpdate,
    StudentResponse
)


Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Student Management API",
    description="API quản lý sinh viên theo lớp học",
    version="1.0.0"
)


def response_data(
    status_code: int,
    message: str,
    data,
    error,
    path: str
):
    return {
        "statusCode": status_code,
        "message": message,
        "data": data,
        "error": error,
        "timestamp": datetime.now(timezone.utc),
        "path": path
    }


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError
):
    return JSONResponse(
        status_code=422,
        content=response_data(
            422,
            "Dữ liệu không hợp lệ",
            None,
            exc.errors(),
            request.url.path
        )
    )


@app.exception_handler(Exception)
async def global_exception_handler(
    request: Request,
    exc: Exception
):
    return JSONResponse(
        status_code=500,
        content=response_data(
            500,
            "Đã xảy ra lỗi hệ thống",
            None,
            str(exc),
            request.url.path
        )
    )


@app.get("/students")
def get_students(
    request: Request,
    search: str | None = None,
    class_id: int | None = None,
    db: Session = Depends(get_db)
):
    query = db.query(Student).options(
        joinedload(Student.classroom)
    )

    if search:
        keyword = f"%{search}%"

        query = query.filter(
            (Student.full_name.like(keyword)) |
            (Student.student_code.like(keyword)) |
            (Student.email.like(keyword))
        )

    if class_id is not None:
        query = query.filter(
            Student.class_id == class_id
        )

    students = query.all()

    data = [
        StudentResponse.model_validate(student).model_dump(mode="json")
        for student in students
    ]

    return response_data(
        200,
        "Lấy danh sách sinh viên thành công",
        data,
        None,
        request.url.path
    )


@app.get("/students/{student_id}")
def get_student(
    student_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    student = (
        db.query(Student)
        .options(joinedload(Student.classroom))
        .filter(Student.id == student_id)
        .first()
    )

    if not student:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy sinh viên"
        )

    data = StudentResponse.model_validate(
        student
    ).model_dump(mode="json")

    return response_data(
        200,
        "Lấy thông tin sinh viên thành công",
        data,
        None,
        request.url.path
    )


@app.post(
    "/students",
    status_code=status.HTTP_201_CREATED
)
def create_student(
    student_data: StudentCreate,
    request: Request,
    db: Session = Depends(get_db)
):
    classroom = (
        db.query(Classroom)
        .filter(Classroom.id == student_data.class_id)
        .first()
    )

    if not classroom:
        raise HTTPException(
            status_code=404,
            detail="Lớp học không tồn tại"
        )

    if classroom.status != "active":
        raise HTTPException(
            status_code=400,
            detail="Lớp học không hoạt động"
        )

    student_count = (
        db.query(Student)
        .filter(Student.class_id == classroom.id)
        .count()
    )

    if student_count >= classroom.max_students:
        raise HTTPException(
            status_code=400,
            detail="Lớp học đã đủ số lượng sinh viên"
        )

    existing_code = (
        db.query(Student)
        .filter(
            Student.student_code == student_data.student_code
        )
        .first()
    )

    if existing_code:
        raise HTTPException(
            status_code=400,
            detail="Mã sinh viên đã tồn tại"
        )

    existing_email = (
        db.query(Student)
        .filter(
            Student.email == student_data.email
        )
        .first()
    )

    if existing_email:
        raise HTTPException(
            status_code=400,
            detail="Email đã tồn tại"
        )

    new_student = Student(
        student_code=student_data.student_code,
        full_name=student_data.full_name,
        email=student_data.email,
        age=student_data.age,
        gender=student_data.gender.value,
        class_id=student_data.class_id
    )

    db.add(new_student)
    db.commit()
    db.refresh(new_student)

    new_student.classroom = classroom

    data = StudentResponse.model_validate(
        new_student
    ).model_dump(mode="json")

    return response_data(
        201,
        "Thêm sinh viên thành công",
        data,
        None,
        request.url.path
    )


@app.put("/students/{student_id}")
def update_student(
    student_id: int,
    student_data: StudentUpdate,
    request: Request,
    db: Session = Depends(get_db)
):
    student = (
        db.query(Student)
        .options(joinedload(Student.classroom))
        .filter(Student.id == student_id)
        .first()
    )

    if not student:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy sinh viên"
        )

    data_update = student_data.model_dump(
        exclude_unset=True
    )

    if "student_code" in data_update:
        existing_code = (
            db.query(Student)
            .filter(
                Student.student_code == data_update["student_code"],
                Student.id != student_id
            )
            .first()
        )

        if existing_code:
            raise HTTPException(
                status_code=400,
                detail="Mã sinh viên đã tồn tại"
            )

    if "email" in data_update:
        existing_email = (
            db.query(Student)
            .filter(
                Student.email == data_update["email"],
                Student.id != student_id
            )
            .first()
        )

        if existing_email:
            raise HTTPException(
                status_code=400,
                detail="Email đã tồn tại"
            )

    if "class_id" in data_update:
        new_class_id = data_update["class_id"]

        if new_class_id != student.class_id:
            new_class = (
                db.query(Classroom)
                .filter(Classroom.id == new_class_id)
                .first()
            )

            if not new_class:
                raise HTTPException(
                    status_code=404,
                    detail="Lớp học mới không tồn tại"
                )

            if new_class.status != "active":
                raise HTTPException(
                    status_code=400,
                    detail="Lớp học mới không hoạt động"
                )

            student_count = (
                db.query(Student)
                .filter(
                    Student.class_id == new_class_id,
                    Student.id != student_id
                )
                .count()
            )

            if student_count >= new_class.max_students:
                raise HTTPException(
                    status_code=400,
                    detail="Lớp học mới đã đủ số lượng sinh viên"
                )

    for field, value in data_update.items():
        if field == "gender":
            value = value.value

        setattr(student, field, value)

    db.commit()
    db.refresh(student)

    student = (
        db.query(Student)
        .options(joinedload(Student.classroom))
        .filter(Student.id == student_id)
        .first()
    )

    data = StudentResponse.model_validate(
        student
    ).model_dump(mode="json")

    return response_data(
        200,
        "Cập nhật sinh viên thành công",
        data,
        None,
        request.url.path
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(
    request: Request,
    exc: HTTPException
):
    return JSONResponse(
        status_code=exc.status_code,
        content=response_data(
            exc.status_code,
            exc.detail,
            None,
            {
                "detail": exc.detail
            },
            request.url.path
        )
    )