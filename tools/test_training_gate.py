import unittest
from brake import decide
def entry(g,v,e=None,entry_hash=None):
    return {"generation":g,"eval":{"verdict":v,**(e or {})},"ts":100,"entry_hash":entry_hash}
class Gate(unittest.TestCase):
    def check(self,entries,g=1):
        return decide(entries,g,100,8,"on","dispatch",now=100000)
    def test_await_return(self):
        cycle=entry(0,"CYCLE",{"training_pending":True},"a"*64)
        self.assertFalse(self.check([entry(0,"RESERVED"),cycle])[0])
        self.assertFalse(self.check([cycle,entry(0,"TRAINING_REVIEWED",{"cycle_receipt":"b"*64,"training_receipt_sha256":"c"*64,"review_verdict":"HOLD_PARENT"})])[0])
        reviewed=entry(0,"TRAINING_REVIEWED",{"cycle_receipt":"a"*64,"training_receipt_sha256":"c"*64,"review_verdict":"HOLD_PARENT"})
        self.assertTrue(self.check([cycle,reviewed])[0])
        self.assertFalse(self.check([cycle,entry(0,"TRAINING_REVIEWED",{"cycle_receipt":"a"*64,"training_receipt_sha256":"c"*64,"review_verdict":"PROMOTE"})])[0])
        self.assertTrue(self.check([entry(0,"CYCLE")])[0]) # historical compatibility, not proof of training
if __name__=="__main__": unittest.main()
