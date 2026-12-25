"""One-time scoped bootstrap. Hermes owns subsequent MCP connections and refresh."""
import asyncio

from . import enroll

TOOLS = ["coder_list_workspaces", "coder_get_workspace", "coder_list_templates",
         "coder_create_workspace_build", "coder_workspace_execute"]


def configured():
    from hermes_cli.mcp_config import _get_mcp_servers
    return "coder" in _get_mcp_servers()


def setup(bundle):
    from hermes_cli.mcp_config import _get_mcp_servers, _save_mcp_server
    from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
    from tools.mcp_oauth import HermesTokenStorage

    issuer = enroll.origin(bundle["url"])
    endpoint = issuer + enroll.MCP_PATH
    if bundle["redirect_uri"] != enroll.CALLBACK:
        raise ValueError("Unexpected callback")
    config = {"url": endpoint, "auth": "oauth", "tools": {"include": TOOLS, "prompts": False, "resources": False},
              "oauth": {"scope": enroll.SCOPE, "redirect_uri": enroll.CALLBACK}}
    existing = _get_mcp_servers().get("coder")
    if existing is not None and existing != config:
        raise ValueError("Refusing to overwrite an existing MCP configuration")
    client = OAuthClientInformationFull(
        client_id=bundle["client"], client_secret=bundle["secret"],
        redirect_uris=[enroll.CALLBACK], grant_types=["authorization_code", "refresh_token"],
        response_types=["code"], token_endpoint_auth_method="client_secret_post", scope=enroll.SCOPE)
    token = OAuthToken.model_validate(enroll.tokens(
        bundle, grant_type="authorization_code", code=bundle["code"],
        code_verifier=bundle["code_verifier"], redirect_uri=enroll.CALLBACK, resource=endpoint))

    async def save():
        storage = HermesTokenStorage("coder")
        storage.bind_issuer(issuer)
        await storage.set_client_info(client)
        await storage.set_tokens(token)

    asyncio.run(save())
    if not _save_mcp_server("coder", config):
        raise RuntimeError("Cannot save MCP configuration")
