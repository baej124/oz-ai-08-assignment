"""모든 테이블 정의를 한곳에서 불러온다(Alembic, 스키마 일치 시험용).

업무 코드는 이 파일을 쓰지 않는다.
"""

from app.core.db import Base
from app.modules.audit import models as audit_models
from app.modules.consent import models as consent_models
from app.modules.identity import models as identity_models
from app.modules.programs import models as programs_models
from app.modules.reports import models as reports_models
from app.modules.scoring import models as scoring_models
from app.modules.sessions import models as sessions_models

__all__ = [
    "Base",
    "audit_models",
    "consent_models",
    "identity_models",
    "programs_models",
    "reports_models",
    "scoring_models",
    "sessions_models",
]
