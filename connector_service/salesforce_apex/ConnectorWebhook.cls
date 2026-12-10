// Sends Contact and Opportunity changes to the connector service, signed.
public class ConnectorWebhook implements Queueable, Database.AllowsCallouts {
    private static final String ENDPOINT = 'https://YOUR-PUBLIC-ADDRESS/v1/webhooks/salesforce';
    // From: python -m connector_service.devtools.salesforce_secret <this org's 18-character id>
    private static final String SECRET = 'PASTE-THIS-ORGS-SECRET';

    private final String body;

    private ConnectorWebhook(String body) {
        this.body = body;
    }

    public static void send(String type, List<SObject> records, Boolean isInsert) {
        List<Object> changes = new List<Object>();
        for (SObject record : records) {
            Map<String, Object> fields = new Map<String, Object>();
            if (type == 'contact') {
                Contact c = (Contact) record;
                fields.put('name', c.FirstName == null ? c.LastName : c.FirstName + ' ' + c.LastName);
                fields.put('email', c.Email);
                fields.put('phone', c.Phone);
                fields.put('company_id', c.AccountId);
            } else {
                Opportunity o = (Opportunity) record;
                fields.put('name', o.Name);
                fields.put('stage', o.StageName);
                fields.put('amount', o.Amount == null ? null : String.valueOf(o.Amount));
                fields.put('close_date', o.CloseDate);
                fields.put('company_id', o.AccountId);
            }
            changes.add(new Map<String, Object>{
                'type' => type,
                'action' => isInsert ? 'created' : 'updated',
                'id' => record.Id,
                'updatedAt' => record.get('SystemModstamp'),
                'fields' => fields
            });
        }
        System.enqueueJob(new ConnectorWebhook(JSON.serialize(new Map<String, Object>{
            'orgId' => UserInfo.getOrganizationId(),
            'records' => changes
        })));
    }

    public void execute(QueueableContext context) {
        String timestamp = String.valueOf(Datetime.now().getTime() / 1000);
        Blob mac = Crypto.generateMac('hmacSHA256', Blob.valueOf(timestamp + '.' + body), Blob.valueOf(SECRET));
        HttpRequest request = new HttpRequest();
        request.setEndpoint(ENDPOINT);
        request.setMethod('POST');
        request.setHeader('Content-Type', 'application/json');
        request.setHeader('Connector-Signature', 't=' + timestamp + ',v1=' + EncodingUtil.convertToHex(mac));
        request.setBody(body);
        request.setTimeout(20000);
        new Http().send(request);
    }
}
