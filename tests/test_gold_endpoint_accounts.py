import unittest

from quantlab.gold_endpoint_accounts import holding, account


class EndpointTests(unittest.TestCase):
    def test_trades_actions_and_basis(self):
        days = ["2019-01-01","2019-01-02","2019-01-03"]
        tape = {1:{0:(0,10),2:(0,11)}}
        adjusted = {(1,0):100,(1,2):110}
        def check(actions):
            return holding(1,0,2,days,tape,{}, {},actions,adjusted)
        self.assertEqual(check({}),("endpoint",1.1))
        self.assertEqual(check(None)[0],"inventory unavailable")
        self.assertEqual(check({1:[days[2]]})[0],"action review")
        self.assertEqual(check({1:[days[0]]})[0],"endpoint")
        adjusted[1,2]=120
        self.assertEqual(check({})[0],"basis review")
        del tape[1][0]
        self.assertEqual(check({})[0],"execution")

    def test_cost_on_both_sides_and_terminal_mark(self):
        a,b,c="2018-01-01","2018-04-01","2018-07-01"
        orders={a:{1:("endpoint",1.10)},b:{2:("strict",.90)}}
        def run(label):
            return account(orders,[(a,b),(b,c)],label,5,1)
        self.assertIn("block",run("archive"))
        result=run("endpoint")
        self.assertAlmostEqual(result["nav"],1.1*.9*(1-.0005)/(1+.0005)**2)
        self.assertNotIn("volatility",result)
        self.assertGreater(result["quarter_end_drawdown"],.10)
        self.assertEqual(len(result["path"]),2)

    def test_action_boundaries_and_interim_spike(self):
        from quantlab.gold_endpoint_review import screen
        days=["2019-01-01","2019-01-02","2019-01-03"]
        tape={1:{0:(0,10),1:(.5,15),2:(-1/3,10)}}
        def reasons(events):
            return screen(1,0,2,days,"strict",1,tape,{},{},{1:events},{(1,0):10,(1,2):10})
        self.assertEqual(reasons([(days[0],"split",1,2,False)]),["extreme daily return"])
        self.assertIn("split review",reasons([(days[2],"split",1,2,False)]))
        self.assertIn("invalid cash terms",reasons([(days[1],"cash",1,1,True)]))
        self.assertIn("multiple actions",reasons([(days[1],"cash",1,1,False)]*2))

    def test_flags_never_unblock_or_suppress_completed_arithmetic(self):
        from quantlab.gold_endpoint_review import review
        blocked={"block":"execution"}
        review(blocked,[{"flags":["split review"]}])
        self.assertEqual(blocked["status"],"blocked")
        result={"nav":2.0,"path":[]}
        review(result,[])
        self.assertEqual(result["status"],"review")
        self.assertEqual(result["nav"],2.0)
