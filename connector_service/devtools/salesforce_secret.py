"""Prints the secret to paste into one org's Apex class.

    python -m connector_service.devtools.salesforce_secret <orgId>
"""

import sys

from connector_service.application.crm_webhooks import salesforce_secret
from connector_service.config.settings import load_settings

master = load_settings().salesforce_webhook_secret
if not master:
    sys.exit("SALESFORCE_WEBHOOK_SECRET is not set")
print(salesforce_secret(master, sys.argv[1]))
