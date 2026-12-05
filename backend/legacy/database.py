import datetime
import json
import os
from pathlib import Path

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_PATH = Path(
    os.environ.get(
        "LEGACY_DATABASE_PATH", str(Path(__file__).resolve().parents[1] / "wuhan_ev.db")
    )
)
engine = create_engine(
    f"sqlite:///{DATABASE_PATH.as_posix()}",
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False)
    password = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.now)


class Scenario(Base):
    __tablename__ = "scenarios"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scenario_name = Column(String(100), nullable=False)
    algorithm_used = Column(String(100), nullable=False)
    parameters = Column(Text, nullable=False)
    results = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.now)


Base.metadata.create_all(bind=engine)


def create_user(username: str, password_raw: str):
    """Create a legacy account used by the retained login endpoints."""
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.username == username).first()
        if existing:
            return None
        new_user = User(username=username, password=password_raw)
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        return new_user.id
    except Exception as exc:
        db.rollback()
        print(f"User registration failed: {exc}")
        return None
    finally:
        db.close()


def verify_user(username: str, password_raw: str):
    """Verify a legacy account used by the retained login endpoints."""
    db = SessionLocal()
    try:
        user = (
            db.query(User)
            .filter(
                User.username == username,
                User.password == password_raw,
            )
            .first()
        )
        return user.id if user else None
    finally:
        db.close()


def _get_archive_user_id(db):
    """Return the shared local archive owner; report APIs require no login."""
    username = "local_report_archive"
    user = db.query(User).filter(User.username == username).first()
    if user:
        return user.id

    user = User(username=username, password="")
    db.add(user)
    db.flush()
    return user.id


def save_scenario_to_db(
    name: str,
    algo: str,
    params_dict: dict,
    results_list: list,
    user_id: int | None = None,
):
    """Persist a report and return its id, or None if persistence fails."""
    db = SessionLocal()
    try:
        owner_id = user_id or _get_archive_user_id(db)
        new_record = Scenario(
            user_id=owner_id,
            scenario_name=name.strip(),
            algorithm_used=algo,
            parameters=json.dumps(params_dict, ensure_ascii=False),
            results=json.dumps(results_list, ensure_ascii=False),
        )
        db.add(new_record)
        db.commit()
        db.refresh(new_record)
        return new_record.id
    except Exception as exc:
        db.rollback()
        print(f"Report persistence failed: {exc}")
        return None
    finally:
        db.close()


def get_user_scenarios_from_db(user_id: int):
    """Retained for compatibility with the legacy account-based endpoint."""
    db = SessionLocal()
    try:
        return (
            db.query(Scenario)
            .filter(Scenario.user_id == user_id)
            .order_by(Scenario.created_at.desc())
            .all()
        )
    finally:
        db.close()


def get_all_scenarios_from_db():
    """Return every archived report, including records created by the old UI."""
    db = SessionLocal()
    try:
        return db.query(Scenario).order_by(Scenario.created_at.desc()).all()
    finally:
        db.close()


def get_scenario_from_db(scenario_id: int):
    """Return a detached report record by id."""
    db = SessionLocal()
    try:
        return db.query(Scenario).filter(Scenario.id == scenario_id).first()
    finally:
        db.close()
