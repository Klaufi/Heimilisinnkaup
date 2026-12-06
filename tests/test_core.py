import sys
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'source'))
import core as c

T = datetime(2026,12,6,10,0,tzinfo=timezone.utc)

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.p = c.new_product('Handsápa','Baðherbergi')
        self.store = {'enabled':True,'hours':{'sun':[['09:00','21:00']]}}

    def test_open_boundaries(self):
        self.assertFalse(c.store_open(self.store,T.replace(hour=8,minute=59)))
        self.assertTrue(c.store_open(self.store,T.replace(hour=9)))
        self.assertTrue(c.store_open(self.store,T.replace(hour=20,minute=59)))
        self.assertFalse(c.store_open(self.store,T.replace(hour=21)))

    def test_weekly_opening_and_midnight(self):
        self.store['hours'] = {'sun': [['00:00', '24:00']]}
        self.assertTrue(c.store_open(self.store, T.replace(hour=23, minute=59)))
        self.assertFalse(c.store_open(self.store, T.replace(hour=23, minute=59) + timedelta(minutes=1)))
        self.store['hours'] = {'sun': [['22:00', '02:00']]}
        self.assertTrue(c.store_open(self.store, T + timedelta(hours=15)))
        self.assertFalse(c.store_open(self.store, T + timedelta(hours=16)))

    def test_bad_schedule_fails_closed(self):
        self.store['hours']['sun']=[['09:00','25:00']]
        self.assertFalse(c.store_open(self.store,T))

    def test_reminders(self):
        self.assertFalse(c.reminder_allowed(self.store,T,T-timedelta(seconds=59),None,1))
        self.assertTrue(c.reminder_allowed(self.store,T,T-timedelta(seconds=60),None,1))
        self.assertFalse(c.reminder_allowed(self.store,T,T-timedelta(minutes=5),T-timedelta(minutes=29),1))
        self.assertTrue(c.reminder_allowed(self.store,T,T-timedelta(minutes=5),T-timedelta(minutes=30),1))
        self.assertFalse(c.reminder_allowed(self.store,T,T-timedelta(minutes=5),None,0))

    def test_request_edit_purchase_undo(self):
        p=c.request(self.p,0,'user1',T,2,'3ja laga',['zone.bonus'])
        p=c.edit_request(p,1,3,'stór pakki',['zone.kronan'])
        self.assertEqual(p['request']['actor'],'user1')
        self.assertEqual(p['request']['at'],T.isoformat())
        q=c.purchase(p,2,'user2',T,'zone.kronan')
        self.assertEqual(q['history'][0]['quantity'],3)
        self.assertEqual(q['history'][0]['actor'],'user2')
        r=c.undo_purchase(q,3,q['history'][0]['id'],T+timedelta(minutes=1))
        self.assertEqual(r['request'],p['request'])
        self.assertEqual(r['history'],[])
        self.assertEqual(self.p['revision'],0)

    def test_concurrent_edits(self):
        p=c.request(self.p,0,'user1',T)
        with self.assertRaises(c.Conflict): c.request(p,0,'user2',T)
        with self.assertRaises(c.Conflict): c.purchase(p,0,'user2',T)

    def test_new_request_blocks_undo(self):
        p=c.request(self.p,0,'user1',T)
        q=c.purchase(p,1,'user2',T)
        r=c.request(q,2,'user3',T)
        with self.assertRaises(c.Conflict): c.undo_purchase(r,3,q['history'][0]['id'],T)

    def test_expiry(self):
        p=c.request(self.p,0,'user1',T)
        p=c.purchase(p,1,'user2',T)
        with self.assertRaises(c.Conflict): c.undo_purchase(p,2,p['history'][0]['id'],T+timedelta(hours=25))

    def test_temporary_product(self):
        p=c.new_product('Mjólk','Annað',temporary=True)
        p=c.request(p,0,'user1',T)
        p=c.purchase(p,1,'user2',T)
        self.assertTrue(p['archived'])
        p=c.undo_purchase(p,2,p['history'][0]['id'],T)
        self.assertFalse(p['archived'])
        self.assertIsNotNone(p['request'])

    def test_preference_is_not_restriction(self):
        p=c.request(self.p,0,'user1',T,stores=['zone.kronan'])
        self.assertFalse(c.preferred_for(p,'zone.bonus'))
        self.assertTrue(c.preferred_for(p,'zone.kronan'))
        p=c.purchase(p,1,'user2',T,'zone.bonus')
        self.assertEqual(p['history'][0]['store'],'zone.bonus')

    def test_stock_hint(self):
        p=self.p
        for days in (0,10,20,30):
            date=T+timedelta(days=days)
            p=c.request(p,p['revision'],'user1',date)
            p=c.purchase(p,p['revision'],'user1',date)
        self.assertFalse(c.stock_hint(p,T+timedelta(days=38))['check_stock'])
        self.assertTrue(c.stock_hint(p,T+timedelta(days=39))['check_stock'])
        self.assertIsNone(p['request'])

    def test_history_undo_restores_trimmed_record(self):
        p=self.p
        for days in (0,1,2):
            date=T+timedelta(days=days)
            p=c.request(p,p['revision'],'user1',date)
            before=p['history'][:]
            p=c.purchase(p,p['revision'],'user1',date,limit=2)
        p=c.undo_purchase(p,p['revision'],p['history'][-1]['id'],date)
        self.assertEqual(p['history'],before)

    def test_cancel_preserves_history(self):
        p=c.request(self.p,0,'user1',T)
        p=c.purchase(p,1,'user1',T)
        p=c.request(p,2,'user2',T)
        p=c.cancel(p,3)
        self.assertIsNone(p['request'])
        self.assertEqual(len(p['history']),1)

if __name__=='__main__': unittest.main()
