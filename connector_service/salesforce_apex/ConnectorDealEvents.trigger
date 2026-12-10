trigger ConnectorDealEvents on Opportunity (after insert, after update) {
    ConnectorWebhook.send('deal', Trigger.new, Trigger.isInsert);
}
