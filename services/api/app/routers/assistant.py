from fastapi import APIRouter, Depends

from app.deps import AuthenticatedUser, get_current_user, get_uow
from app.repositories.interfaces import UnitOfWork
from app.schemas import AssistantChatIn, AssistantChatOut, SuccessEnvelope
from app.services.assistant_service import DataBackedAssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])


@router.post("/chat", response_model=SuccessEnvelope[AssistantChatOut])
def assistant_chat(
    payload: AssistantChatIn,
    _: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
) -> SuccessEnvelope[AssistantChatOut]:
    reply = DataBackedAssistantService(uow).chat(payload.message)
    return SuccessEnvelope(data=reply)
