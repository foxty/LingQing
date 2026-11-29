"""基础设施层 - Infrastructure Layer.

提供系统底层基础设施服务：
- llm: LLM模型管理
- storage: 文件和向量存储
- fs_text: rooted filesystem text search/list/resolve
- sandbox: sandbox controller HTTP client
- live_app_sdk: on-disk Python SDK bootstrap for live apps
- db: SQLAlchemy session, models, repositories
- logging: structured application logging
- crypto: Fernet field encryption (``FieldCipher``)
- oauth: OAuth 2.0 protocol adapters (token client, PKCE)
- observability: 可观测性（metrics, tracing）
"""
