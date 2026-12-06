"""환경 설정. 모든 값은 환경변수(.env)로 바꿀 수 있다 → 어느 컴퓨터에서든 같은 코드로 실행."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", BASE_DIR / "artifacts"))
# 프론트엔드 주소 (쉼표로 여러 개). 다른 컴퓨터의 프론트엔드가 접속하려면 그 주소를 넣는다
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
RISK_THRESHOLD = float(os.getenv("RISK_THRESHOLD", "4"))
DEFAULT_DATE = os.getenv("DEFAULT_DATE", "2026-10-15")
# 기상청 단기예보 API 키 (공공데이터포털). 인코딩된 키를 그대로 넣어도 된다
KMA_API_KEY = os.getenv("KMA_API_KEY", "").strip()
# 타슈 Open API 키 (타슈 앱 > 자전거정보 > OpenAPI). 실시간 재고
TASHU_API_KEY = os.getenv("TASHU_API_KEY", "").strip()
# 서버가 뒤에서 실시간 예측·재고를 미리 받아 두기 (접속자가 기다리지 않게). 테스트에서는 끈다.
KEEP_WARM = os.getenv("KEEP_WARM", "1") == "1"
# 배포용 접속 비밀번호. 비워 두면 비밀번호 없이 열린다 (내 컴퓨터에서 개발할 때)
APP_USER = os.getenv("APP_USER", "tashu").strip()
APP_PASSWORD = os.getenv("APP_PASSWORD", "").strip()
# 빌드한 화면(frontend/dist)이 있으면 서버가 같은 주소로 화면도 내보낸다
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", BASE_DIR.parent / "frontend" / "dist"))
# 실제 도로 경로용 OSRM 주소. 배포 서버는 docker compose 안의 osrm, 비우면 직선으로 그린다
# 기본값은 OSRM 공개 시험 서버 (개발용: 느리고 가끔 멈춤, 실제 서비스에는 쓰지 말 것)
OSRM_URL = os.getenv("OSRM_URL", "https://router.project-osrm.org").strip().rstrip("/")
