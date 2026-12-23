from fastapi import APIRouter, Depends
from fastapi.requests import HTTPConnection

from app.api.local_session import router as session_router
from app.api.routes.analysis_g2 import router as analysis_g2_router
from app.api.routes.avatar_drivers import router as avatar_drivers_router
from app.api.routes.compete import router as compete_router
from app.api.routes.courses import router as course_router
from app.api.routes.decks import router as decks_router
from app.api.routes.diagnostics import router as diagnostics_router
from app.api.routes.history import router as history_router
from app.api.routes.learner import router as learner_router
from app.api.routes.lessons import router as lessons_router
from app.api.routes.memory import router as memory_router
from app.api.routes.minigames import router as minigames_router
from app.api.routes.mobile_access import router as mobile_access_router
from app.api.routes.notes import router as notes_router
from app.api.routes.pages import router as pages_router
from app.api.routes.review import router as review_router
from app.api.routes.practice import router as practice_router
from app.api.routes.progress import router as progress_router
from app.api.routes.model_connections import router as models_router
from app.api.routes.sample import router as sample_router
from app.api.routes.scenes import router as scenes_router
from app.api.routes.settings_v2 import router as settings_router
from app.api.routes.solve import router as solve_router
from app.api.routes.specialties import router as specialties_router
from app.api.routes.supervision import router as supervision_router
from app.api.routes.tracks import router as tracks_router
from app.api.routes.tutors import router as tutor_router
from app.api.routes.voice import router as voice_router
from app.llm.cache import work_on_course



async def _name_course(connection: HTTPConnection) -> None:
    # Not a plain function: that would run in a thread, and what it notes would be lost.
    work_on_course(connection.path_params.get("course_id"))


router = APIRouter(prefix="/api/v2", tags=["v2"], dependencies=[Depends(_name_course)])
router.include_router(session_router)
router.include_router(sample_router)
router.include_router(models_router)
router.include_router(settings_router)
router.include_router(tutor_router)
router.include_router(avatar_drivers_router)
router.include_router(diagnostics_router)
router.include_router(tracks_router)
router.include_router(course_router)
router.include_router(decks_router)
router.include_router(analysis_g2_router)
router.include_router(history_router)
router.include_router(learner_router)
router.include_router(lessons_router)
router.include_router(minigames_router)
router.include_router(review_router)
router.include_router(practice_router)
router.include_router(progress_router)
router.include_router(memory_router)
router.include_router(mobile_access_router)
router.include_router(notes_router)
router.include_router(pages_router)
router.include_router(solve_router)
router.include_router(supervision_router)
router.include_router(compete_router)
router.include_router(scenes_router)
router.include_router(specialties_router)
router.include_router(voice_router)
