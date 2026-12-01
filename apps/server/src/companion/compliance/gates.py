"""合规门禁：写接口与对话入口复用的前置校验，不通过时抛 HTTPException（中文可操作提示）。

- ensure_declared(session)                    未做年龄声明 -> 403
- ensure_relation_allowed(session, relation)  未成年人且关系不在白名单 -> 403
- ensure_cloud_consent(session, settings)     云端 llm/embedding 未获同意 -> 403
- ensure_persona_relation_allowed(session, p) 对已有人物重新校验关系（对话、回滚时用）
"""

from fastapi import HTTPException
from sqlmodel import Session, select

from companion.compliance import declaration
from companion.compliance.network import extract_host, is_loopback_host
from companion.compliance.relations import is_minor_relation_allowed
from companion.config import Settings
from companion.db.models import CloudConsent, Persona, ProviderKind

NOT_DECLARED_DETAIL = (
    "请先完成年龄声明与用户协议确认（首次运行向导的最后一步，或设置页的“年龄声明”），再继续操作。"
)
MINOR_FORBIDDEN_DETAIL = (
    "根据相关规定，未成年人模式下不能使用亲属或伴侣类的虚拟人物。"
    "未成年人模式只开放朋友、老师、同学和虚构角色；如果年龄声明有误，请在设置中重新声明。"
)
# 会把用户数据发往 llm_base_url 的 Provider 类型 -> 对应的“选了云端实现”的配置字段
CLOUD_KINDS = (ProviderKind.LLM, ProviderKind.EMBEDDING)
_CLOUD_PROVIDER_NAME = "openai_compat"
# 云端同意可勾选的数据类别（向导里逐项告知）
CLOUD_DATA_CATEGORIES: tuple[str, ...] = (
    "chat_content",  # 对话内容
    "persona_profile",  # 人物档案（关系、性格条目等）
    "life_events",  # 人生经历文本（含经 embedding 发送的向量化文本）
    "memory_facts",  # 对话中积累的记忆
    "audio",  # 语音（TTS/ASR，后续阶段）
)


def ensure_declared(session: Session) -> None:
    """没有已同意的年龄声明记录时拒绝（用于所有写接口）。"""
    if not declaration.is_declared(session):
        raise HTTPException(status_code=403, detail=NOT_DECLARED_DETAIL)


def ensure_relation_allowed(session: Session, relation_text: str) -> None:
    """未成年人模式下，关系文本不在白名单（或命中亲属/伴侣词）时拒绝；成人不受限。"""
    if declaration.is_minor(session) and not is_minor_relation_allowed(relation_text):
        raise HTTPException(status_code=403, detail=MINOR_FORBIDDEN_DETAIL)


def ensure_persona_relation_allowed(session: Session, persona: Persona) -> None:
    """对已存在的人物重新校验关系，覆盖“先成人创建、后改声明为未成年”的存量数据。"""
    ensure_relation_allowed(session, persona.relation_to_user)


def cloud_hosts_in_use(settings: Settings) -> list[tuple[str, str]]:
    """当前配置下会向非回环主机发送数据的 (provider_kind, host) 列表。"""
    host = extract_host(settings.llm_base_url)
    in_use: list[tuple[str, str]] = []
    selected = {
        ProviderKind.LLM: settings.llm_provider,
        ProviderKind.EMBEDDING: settings.embedding_provider,
    }
    for kind in CLOUD_KINDS:
        if selected[kind] != _CLOUD_PROVIDER_NAME:
            continue
        # 地址为空时 Provider 自己会报“未填写地址”，这里没有数据外发，不需要同意
        if host and not is_loopback_host(host):
            in_use.append((kind.value, host))
    return in_use


def has_cloud_consent(session: Session, provider_kind: str, host: str) -> bool:
    """是否存在该 kind + host 的未撤销云端同意。"""
    stmt = select(CloudConsent).where(
        CloudConsent.provider_kind == provider_kind,
        CloudConsent.host == host.lower(),
        CloudConsent.revoked_at == None,  # noqa: E711
    )
    return session.exec(stmt).first() is not None


def ensure_cloud_consent(session: Session, settings: Settings) -> None:
    """llm / embedding 指向非回环地址时，必须有未撤销且 host 匹配的 CloudConsent。

    回环地址（本地 Ollama）与 echo / hash 等本地 Provider 不受限。
    """
    for kind, host in cloud_hosts_in_use(settings):
        if not has_cloud_consent(session, kind, host):
            raise HTTPException(
                status_code=403,
                detail=(
                    f"对话内容将发送到第三方服务 {host}（{kind}），需要你先明确同意。"
                    "请到设置页的“云端处理同意”里确认服务商与数据类别后再继续。"
                ),
            )
