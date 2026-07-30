from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel
from datetime import datetime, date
from enum import Enum


class Priority(str, Enum):
    LOW = "Basse"
    NORMAL = "Normale"
    HIGH = "Élevée"
    URGENT = "Urgente"
    IMMEDIATE = "Immédiate"


class RedmineUser(BaseModel):
    id: int
    name: Optional[str] = None
    login: Optional[str] = None
    mail: Optional[str] = None
    
    def __str__(self):
        return self.name or self.login or f"User {self.id}"


class RedmineStatus(BaseModel):
    id: int
    name: str


class RedminePriority(BaseModel):
    id: int
    name: str


class RedmineProject(BaseModel):
    id: int
    name: str
    identifier: Optional[str] = None
    description: Optional[str] = None
    status: Optional[int] = None


class RedmineJournal(BaseModel):
    id: int
    notes: Optional[str] = None
    created_on: datetime
    # None quand REDMINE_EXPOSE_USERS=false : le client retire la signature.
    user: Optional[RedmineUser] = None


class RedmineRef(BaseModel):
    """Référence légère id/nom (catégorie, version, parent...)."""
    id: int
    name: Optional[str] = None


class RedmineAttachment(BaseModel):
    id: int
    filename: str
    filesize: Optional[int] = None
    content_type: Optional[str] = None
    description: Optional[str] = None
    content_url: Optional[str] = None
    created_on: Optional[datetime] = None


class RedmineCustomField(BaseModel):
    id: int
    name: Optional[str] = None
    # str pour un champ simple, list pour un champ multi-valeurs.
    value: Optional[Union[str, List[str]]] = None


class RedmineIssue(BaseModel):
    id: int
    subject: str
    description: Optional[str] = ""
    status: RedmineStatus
    priority: RedminePriority
    project: RedmineProject
    tracker: Optional["RedmineTracker"] = None
    author: Optional[RedmineUser] = None
    assigned_to: Optional[RedmineUser] = None
    category: Optional[RedmineRef] = None
    fixed_version: Optional[RedmineRef] = None
    parent: Optional[RedmineRef] = None
    done_ratio: Optional[int] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    estimated_hours: Optional[float] = None
    spent_hours: Optional[float] = None
    created_on: datetime
    updated_on: datetime
    journals: Optional[List[RedmineJournal]] = []
    attachments: Optional[List[RedmineAttachment]] = []
    custom_fields: Optional[List[RedmineCustomField]] = []


class CreateIssueRequest(BaseModel):
    project_id: Optional[int] = None
    subject: str
    description: str
    priority_id: int = 2
    tracker_id: int = 2
    assigned_to_id: Optional[int] = None
    files: Optional[List[str]] = []
    parent_issue_id: Optional[int] = None
    estimated_hours: Optional[float] = None


class UpdateIssueRequest(BaseModel):
    subject: Optional[str] = None
    description: Optional[str] = None
    status_id: Optional[int] = None
    priority_id: Optional[int] = None
    assigned_to_id: Optional[int] = None
    estimated_hours: Optional[float] = None
    notes: Optional[str] = None


class RedmineTracker(BaseModel):
    id: int
    name: str
    default_status: Optional[RedmineStatus] = None


class RedmineTimeEntry(BaseModel):
    id: int
    project: RedmineProject
    # None quand REDMINE_EXPOSE_USERS=false : le client retire l'identité.
    user: Optional[RedmineUser] = None
    issue: Optional[Dict[str, Any]] = None
    hours: float
    comments: str
    spent_on: datetime
    created_on: datetime
    updated_on: datetime


class CreateTimeEntryRequest(BaseModel):
    issue_id: Optional[int] = None
    project_id: Optional[int] = None
    hours: float
    comments: str
    spent_on: Optional[datetime] = None
    activity_id: Optional[int] = None


class IssueSearchRequest(BaseModel):
    project_id: Optional[int] = None
    assigned_to_id: Optional[int] = None
    # entier (id de statut) ou littéral Redmine : "open", "closed", "*"
    status_id: Optional[Union[int, str]] = None
    tracker_id: Optional[int] = None
    subject: Optional[str] = None
    # filtrage par champ perso : {"5": "Support"} -> cf_5=Support dans la requête
    custom_fields: Optional[Dict[str, str]] = None
    limit: int = 25
    offset: int = 0


# RedmineIssue référence RedmineTracker (défini plus haut) en forward ref.
RedmineIssue.model_rebuild()
