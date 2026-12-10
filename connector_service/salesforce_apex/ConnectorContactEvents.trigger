trigger ConnectorContactEvents on Contact (after insert, after update) {
    ConnectorWebhook.send('contact', Trigger.new, Trigger.isInsert);
}
