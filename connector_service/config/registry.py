"""The one place that maps a connector name to its adapter.

To add an adapter, add one `adapters.register(...)` line at the bottom. Add
lines; don't reorder them, so two branches merge cleanly.
"""

from __future__ import annotations

from collections.abc import Callable

from connector_service.core.errors import ConnectorError

# connector name -> the kind of port its adapter implements
CONNECTORS = {
    "slack": "chat",
    "teams": "chat",
    "gmail": "email",
    "outlook": "email",
    "hubspot": "crm",
    "salesforce": "crm",
    "gcalendar": "calendar",
    "gdrive": "files",
    "jira": "issues",
    "whatsapp": "messaging",
    "anthropic": "llm",
    "openai": "llm",
    "gemini": "llm",
}


class AdapterRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, tuple[Callable | None, Callable | None]] = {}

    def register(self, connector: str, *, real: Callable | None = None, fake: Callable | None = None) -> None:
        old_real, old_fake = self._factories.get(connector, (None, None))
        self._factories[connector] = (real or old_real, fake or old_fake)

    def has(self, connector: str, *, use_fake: bool) -> bool:
        real, fake = self._factories.get(connector, (None, None))
        return (fake if use_fake else real) is not None

    def get(self, connector: str, *, use_fake: bool):
        real, fake = self._factories.get(connector, (None, None))
        factory = fake if use_fake else real
        if factory is None:
            raise ConnectorError("NOT_FOUND", f"Connector '{connector}' is not available")
        return factory()


adapters = AdapterRegistry()

from connector_service.adapters.chat.fake_chat import FakeChat  # noqa: E402
from connector_service.adapters.chat.fake_teams import FakeTeams  # noqa: E402
from connector_service.adapters.crm.fake_crm import FakeCRM  # noqa: E402

adapters.register("slack", fake=FakeChat)
adapters.register("teams", fake=FakeTeams)
adapters.register("hubspot", fake=FakeCRM)
adapters.register("salesforce", fake=FakeCRM)

from connector_service.adapters.email.fake_email import FakeEmail  # noqa: E402

adapters.register("gmail", fake=FakeEmail)
adapters.register("outlook", fake=FakeEmail)

# The sign-in half of each adapter, keyed the same way.
oauth_adapters = AdapterRegistry()

# Bridge logins (pairing, status, logout). Same shape as oauth_adapters.
bridge_adapters = AdapterRegistry()


def _slack_oauth():
    from connector_service.adapters.chat.slack_oauth import SlackOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return SlackOAuth(settings.slack_client_id, settings.slack_client_secret)


oauth_adapters.register("slack", real=_slack_oauth)


def _slack_chat():
    from connector_service.adapters.chat.slack_chat import SlackChat

    return SlackChat()


adapters.register("slack", real=_slack_chat)

# Read-only passthrough to a vendor's own API, keyed the same way. No fakes.
raw_adapters = AdapterRegistry()


def _slack_raw():
    from connector_service.adapters.chat.slack_raw import SlackRaw

    return SlackRaw()


raw_adapters.register("slack", real=_slack_raw)


def _gmail_oauth():
    from connector_service.adapters.email.google_oauth import GMAIL_SCOPES, GoogleOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return GoogleOAuth(settings.google_client_id, settings.google_client_secret, GMAIL_SCOPES)


oauth_adapters.register("gmail", real=_gmail_oauth)


def _gmail_email():
    from connector_service.adapters.email.gmail_email import GmailEmail

    return GmailEmail()


adapters.register("gmail", real=_gmail_email)


def _outlook_oauth():
    from connector_service.adapters.email.microsoft_oauth import OUTLOOK_SCOPES, MicrosoftOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return MicrosoftOAuth(
        settings.microsoft_client_id,
        settings.microsoft_client_secret,
        OUTLOOK_SCOPES,
        tenant=settings.microsoft_tenant,
    )


oauth_adapters.register("outlook", real=_outlook_oauth)


def _outlook_email():
    from connector_service.adapters.email.outlook_email import OutlookEmail

    return OutlookEmail()


adapters.register("outlook", real=_outlook_email)


def _hubspot_oauth():
    from connector_service.adapters.crm.hubspot_oauth import HubSpotOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return HubSpotOAuth(settings.hubspot_client_id, settings.hubspot_client_secret)


oauth_adapters.register("hubspot", real=_hubspot_oauth)


def _hubspot_crm():
    from connector_service.adapters.crm.hubspot_crm import HubSpotCRM

    return HubSpotCRM()


adapters.register("hubspot", real=_hubspot_crm)


def _salesforce_oauth():
    from connector_service.adapters.crm.salesforce_oauth import SalesforceOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return SalesforceOAuth(settings.salesforce_client_id, settings.salesforce_client_secret)


oauth_adapters.register("salesforce", real=_salesforce_oauth)


def _salesforce_crm():
    from connector_service.adapters.crm.salesforce_crm import SalesforceCRM

    return SalesforceCRM()


adapters.register("salesforce", real=_salesforce_crm)

from connector_service.adapters.calendar.fake_calendar import FakeCalendar  # noqa: E402
from connector_service.adapters.files.fake_files import FakeFiles  # noqa: E402

adapters.register("gcalendar", fake=FakeCalendar)
adapters.register("gdrive", fake=FakeFiles)


def _gcalendar_oauth():
    from connector_service.adapters.email.google_oauth import GCALENDAR_SCOPES, GoogleOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return GoogleOAuth(settings.google_client_id, settings.google_client_secret, GCALENDAR_SCOPES)


oauth_adapters.register("gcalendar", real=_gcalendar_oauth)


def _gcalendar():
    from connector_service.adapters.calendar.google_calendar import GoogleCalendar

    return GoogleCalendar()


adapters.register("gcalendar", real=_gcalendar)


def _gdrive_oauth():
    from connector_service.adapters.email.google_oauth import GDRIVE_SCOPES, GoogleOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return GoogleOAuth(settings.google_client_id, settings.google_client_secret, GDRIVE_SCOPES)


oauth_adapters.register("gdrive", real=_gdrive_oauth)


def _gdrive():
    from connector_service.adapters.files.google_drive import GoogleDrive

    return GoogleDrive()


adapters.register("gdrive", real=_gdrive)


def _teams_oauth():
    from connector_service.adapters.email.microsoft_oauth import (
        TEAMS_SCOPES,
        MicrosoftOAuth,
        teams_tenant,
    )
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return MicrosoftOAuth(
        settings.microsoft_client_id,
        settings.microsoft_client_secret,
        TEAMS_SCOPES,
        tenant=teams_tenant(settings.microsoft_tenant),
    )


oauth_adapters.register("teams", real=_teams_oauth)


def _teams_chat():
    from connector_service.adapters.chat.teams_chat import TeamsChat

    return TeamsChat()


adapters.register("teams", real=_teams_chat)

from connector_service.adapters.issues.fake_issues import FakeIssues  # noqa: E402

adapters.register("jira", fake=FakeIssues)


def _jira_oauth():
    from connector_service.adapters.issues.jira_oauth import JiraOAuth
    from connector_service.config.settings import load_settings

    settings = load_settings()
    return JiraOAuth(settings.jira_client_id, settings.jira_client_secret)


oauth_adapters.register("jira", real=_jira_oauth)


def _jira_issues():
    from connector_service.adapters.issues.jira_issues import JiraIssues

    return JiraIssues()


adapters.register("jira", real=_jira_issues)

from connector_service.adapters.whatsapp.fake_whatsapp import FakeWhatsApp  # noqa: E402

adapters.register("whatsapp", fake=FakeWhatsApp)
bridge_adapters.register("whatsapp", fake=FakeWhatsApp)


def _whatsapp_provisioning():
    from connector_service.adapters.whatsapp.mautrix_provisioning import MautrixProvisioning
    from connector_service.config.settings import load_settings

    return MautrixProvisioning(load_settings())


bridge_adapters.register("whatsapp", real=_whatsapp_provisioning)


def _whatsapp_messaging():
    from connector_service.adapters.whatsapp.mautrix_messaging import MautrixMessaging
    from connector_service.config.settings import load_settings

    return MautrixMessaging(load_settings())


adapters.register("whatsapp", real=_whatsapp_messaging)


# Language models: connected with the account's own API key (catalog auth "key").
from connector_service.adapters.llm.fake_llm import FakeLlm  # noqa: E402

for _llm in ("anthropic", "openai", "gemini"):
    adapters.register(_llm, fake=FakeLlm)


def _anthropic_llm():
    from connector_service.adapters.llm.anthropic_llm import AnthropicLlm

    return AnthropicLlm()


def _openai_llm():
    from connector_service.adapters.llm.openai_llm import OpenAiLlm

    return OpenAiLlm()


def _gemini_llm():
    from connector_service.adapters.llm.gemini_llm import GeminiLlm

    return GeminiLlm()


adapters.register("anthropic", real=_anthropic_llm)
adapters.register("openai", real=_openai_llm)
adapters.register("gemini", real=_gemini_llm)
