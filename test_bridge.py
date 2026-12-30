import time
import unittest
from unittest.mock import patch
import bridge


class BridgeTests(unittest.TestCase):
    def test_owner(self):
        msg = dict(chat=dict(type='private', id=123), date=time.time()-2, text='test', **{'from':{'id':123}})
        self.assertTrue(bridge.allowed(msg,123))
        for change in [{'from':{'id':1}}, {'chat':dict(type='group',id=123)}, {'date':0}, {'forward_origin':{'type':'user'}}]:
            self.assertFalse(bridge.allowed(msg | change,123))

    @patch('bridge.panel')
    def test_stop(self, api):
        s = bridge.Session()
        s.answer('/confirm')
        s.answer('/off')
        s.answer('/cancel')
        s.answer('/confirm')
        api.assert_not_called()
        s.answer('/off')
        s.answer('/confirm')
        s.answer('/confirm')
        api.assert_called_once_with('/stop', {})

    @patch('bridge.panel',return_value={'answer':'ok'})
    def test_history(self, api):
        s = bridge.Session()
        for _ in range(10):
            s.answer('question')
        self.assertEqual(len(api.call_args.args[1]),11)
        s.answer('/new')
        self.assertFalse(s.history)


if __name__ == '__main__':
    unittest.main()
