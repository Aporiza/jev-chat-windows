"""End-to-end ranking contracts using synthetic conversations, no network requests."""
import json
import unittest
from itertools import permutations
from core.recommend import rank
from research.reply_service import run, Problem, valid_model
from research.library import library


class EvidenceTest(unittest.TestCase):
    def test_event_binding_is_stronger_than_position_and_preference(self):
        for a,b in [('九点','十点'),('十点','九点')]:
            msg=f'阿文：采访定在{a}，彩排定在{b}。；阿文：采访是几点？'
            good=f'采访是{a}。'
            for seq in permutations([good,f'采访是{b}呀，谢谢啦！','我再查查。']):
                r=rank(msg,seq,prefs=dict(brief=-1,warm=1,formal=-1))
                self.assertEqual(r['reply'],good)
                self.assertNotIn(f'采访是{b}呀，谢谢啦！',r['allowed'])

    def test_declarative_binding_without_question(self):
        text='采访定在九点，彩排定在十点。'
        self.assertEqual(rank(text,['采访十点，彩排九点。','采访九点，彩排十点。'])['allowed'],
                         ['采访九点，彩排十点。'])

    def test_cancelled_or_proposed_slot_is_not_confirmed(self):
        for msg in ['采访九点取消了；采访几点？','采访九点，彩排十点；采访改到十点可以吗？；采访几点？']:
            with self.subTest(msg=msg):
                self.assertFalse(rank(msg,['采访九点','采访十点'])['reply'])

    def test_bound_order_with_strategy(self):
        msg='采访九点，彩排十点；采访几点？'
        candidates=[dict(text='采访十点。',strategy='direct'),dict(text='采访九点。',strategy='explain')]
        r=complete(msg,candidates,relation='colleague',favored='direct')
        self.assertEqual(r['reply'],'采访九点。')
        self.assertEqual(complete('收到资料了',[dict(text='谢谢你。',strategy='thanks'),dict(text='收到。',strategy='direct')],
                                  favored='direct')['reply'],'收到。')

    def test_attribute_speaker_revision_and_unit(self):
        cases=[
            ('游园会19:00抽奖，18:45发纪念品。；小张：游园会几点发纪念品？','游园会18:45发纪念品','游园会19:00发纪念品'),
            ('阿阳：我九点到；小东：我十点到；同学：阿阳几点到？','阿阳九点到','阿阳十点到'),
            ('采访九点，彩排十点；采访改到十一点；采访几点？','采访十一点。','采访九点。'),
            ('培训原定14:00；培训改到15:00。','培训15:00。','培训14:00。'),
            ('红茶两杯，奶茶三杯。；红茶几杯？','红茶两杯。','奶茶两杯。'),
            ('我：红队六份，蓝队八份；我：我是红队的。；队长：你们队要几份？','我们队要六份','我们队要八份'),
            ('南区周二，东区周五。；南区是哪天？','南区是星期二','南区周五'),
        ]
        for text,yes,no in cases:
            with self.subTest(text=text):
                self.assertEqual(rank(text,[no,yes])['allowed'],[yes])

    def test_inventory_and_label_specification(self):
        msg='我：配料每包写着两人份；小良：咱四个人，按包装来；我：家里已经有一包；小良：那还得买几包？'
        self.assertEqual(rank(msg,['再买两包','四个人共要两包，家里有一包，再买一包就好。'])['allowed'],
                         ['四个人共要两包，家里有一包，再买一包就好。'])
        msg='我：架上六卷，里面两卷给明天留了；阿昆：那今天最多能领几卷'
        self.assertEqual(rank(msg,['领六卷','今天最多领四卷，另两卷留给明天。'])['allowed'],
                         ['今天最多领四卷，另两卷留给明天。'])

    def test_time_before_subject_and_latest_change(self):
        text='小明：明天九点采访，十点彩排。'
        self.assertEqual(rank(text+'；采访几点？',['十点','九点'])['allowed'],['九点'])
        self.assertEqual(rank(text+'；小明：采访改到十一点了。',['九点','十一点'])['allowed'],['十一点'])
        self.assertEqual(rank(text+'；小明：采访改到十一点了。；阿青：彩排几点？',
                              ['十一点','十点'])['allowed'],['十点'])

    def test_verified_reserve_precedes_unrelated_events(self):
        msg = '对方：晚上六点到八点陪练可以吗；我：七点一刻我必须离开；对方：你最晚能陪到几点？'
        self.assertEqual(rank(msg,['我能陪到晚上七点零五分','我能陪到19:10'],'accept',10)['allowed'],
                         ['我能陪到晚上七点零五分'])

    def test_wrong_action_cannot_borrow_right_time(self):
        msg='游园会19:00抽奖，18:45发纪念品。；小张：游园会几点发纪念品？'
        self.assertEqual(rank(msg,['游园会18:45抽奖','18:45发纪念品'])['allowed'],['18:45发纪念品'])

    def test_unresolved_does_not_guess_or_hide_clarification(self):
        for msg in ['采访可能是九点，也可能是十点。；采访是几点？',
                    '采访九点，彩排十点。；其中一项改成十一点；采访几点？',
                    '采访九点；采访十点；采访几点？',
                    '彩排九点，走台十点。；采访几点？']:
            with self.subTest(msg=msg):
                self.assertFalse(rank(msg,['采访九点','采访十点'])['reply'])
                self.assertEqual(rank(msg,['采访九点','能确认一下采访时间吗？'])['reply'],'能确认一下采访时间吗？')

    def test_arithmetic_has_evidence_and_rejects_wrong_operands(self):
        cases=[
            ('电影20:00开场，需提前二十分钟到，几点到？','19:40到','19:50到'),
            ('我：一点得走，收拾桌子得留五分钟；小棠：几点停手？','设十二点五十五吧','设十二点五十吧'),
            ('排练厅上午十点到十一点空着；布景半小时，走台四十分钟；差多少？','两项共七十分钟，差十分钟。','差七十分钟。'),
            ('每包两人份，五个人，家里已有一包；还得买几包？','共要三包，再买两包。','再买三包。'),
        ]
        for msg,good,bad in cases:
            with self.subTest(msg=msg):
                result=rank(msg,[bad,good])
                self.assertEqual(result['allowed'],[good])
                self.assertIn('=', ''.join(result['reasons']))
        self.assertFalse(rank('时间暂定20:00，可能提前二十分钟到，几点到？',['19:40到'])['reply'])


def complete(msg, drafts, **extra):
    data=dict(provider='openai',model='sample',mode='assist',message=msg,**extra)
    completion=dict(answer=json.dumps(drafts,ensure_ascii=False),latency_ms=40,input_tokens=10,output_tokens=20)
    return run(data,'',browser=True,completion=completion)


class PipelineTest(unittest.TestCase):
    def test_accept_custom_model_ids_but_never_url_or_key(self):
        d=dict(provider='custom_chat',message='你好',mode='chat')
        for name in ['@cf/org/model','org/model@version','自定义-v1']:
            with self.subTest(name=name):
                self.assertTrue(valid_model(name,False))
                self.assertEqual(run(dict(d,model=name),'',browser=True)['request']['model'],name)
        for name in ['https://example.org/model','sk-danger','model?key=value','AIza'+'a'*35]:
            with self.assertRaises(Problem):
                run(dict(d,model=name),'',browser=True)

    def test_structured_candidate_and_plain_compatibility(self):
        msg='采访九点，彩排十点。；采访几点？'
        for choices in [['采访十点','采访九点'],[{'text':'采访十点','strategy':'direct'},
                                                {'text':'采访九点','strategy':'explain'}]]:
            r=complete(msg,choices)
            self.assertEqual(r['reply'],'采访九点')
            self.assertEqual(r['recommended'],1)
            self.assertEqual(r['baseline'],0)
            self.assertEqual(r['choices'][0]['eligible'],False)
            self.assertEqual(r['choices'][1]['eligible'],True)
            self.assertTrue(r['proof'])
        self.assertEqual(complete(msg,['采访十点','采访十一点'])['action'],'abstain')

    def test_remote_prompts_have_only_opted_in_style(self):
        d=dict(provider='openai',model='sample',mode='assist',message='唉，今天面试又没过。')
        prompt=run(d,'',browser=True)['request']['instructions']
        self.assertIn('共情',prompt)
        d.update(relation='friend',prefs=dict(brief=.25,warm=.75,formal=-.6))
        local=run(d,'',browser=True)['request']['instructions']
        self.assertNotIn('0.75',local)
        d.update(share_style=True)
        shared=run(d,'',browser=True)['request']['instructions']
        self.assertNotEqual(shared,local)
        self.assertNotIn('0.75',shared)
        with self.assertRaises(Problem):
            run(dict(d,relation='自由指令'),'',browser=True)

    def test_user_private_intent_and_boundary_win(self):
        d=dict(provider='openai',model='sample',mode='assist',message='明天下午能替我值班吗？')
        self.assertIn('decision',run(d,'',browser=True))
        self.assertFalse(run(dict(d,intent='wait'),'',browser=True)['called'])
        self.assertFalse(run(dict(d,message='别再联系我了',intent='accept'),'',browser=True)['called'])
        self.assertEqual(complete(d['message'],['我能帮','明天没法去。'],intent='decline')['reply'],'明天没法去。')

class RatingV2Test(unittest.TestCase):
    def test_dialogue_metadata_is_optional_and_bounded(self):
        from research.reply_store import validate
        row = self.sample()
        row['tags'] = ['过度追问','缺少建议']
        validate(row,True)
        row['study']['ranker'] = 'dialogue-v3'
        validate(row,True)
        row['study']['ranker'] = 'unknown'
        with self.assertRaises(Problem):
            validate(row,True)

    def sample(self):
        c=library()[0]
        return dict(id='22222222-0000-4000-8000-000000000001',participant='22222222-0000-4000-9000-000000000002',
                    provider='openai',model='example',mode='assist',version='co-op-v2',case_id=c['case_id'],
                    message=c['dialogue'],reply='七点半碰头',action='reply',score=4,tags=['像我说的'],note='',
                    intent='accept',reserve=None,called=True,latency_ms=200,input_tokens=31,output_tokens=10,
                    candidates=2,blocked=1,personalized=False,feedback_used=False,
                    study=dict(relation='friend',blind=True,consent=True,prompted=True,share_style=False,
                               order=[1,0],choices=[dict(text='八点见',strategy='plain',eligible=False),
                               dict(text='七点半碰头',strategy='direct',eligible=True)],
                               recommended=1,baseline=0,selected=1,usable=[False,True],
                               elapsed_ms=10000,edit='七点半见呀',control=4))

    def test_remote_roundtrip_and_strict_nested_validation(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from research.reply_store import Store
        row=self.sample()
        with TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'ratings.db')
            try:
                s.save(row,True)
            except Problem as exc:
                self.fail(str(exc))
            self.assertEqual(s.list()[0]['study'],row['study'])
            self.assertEqual(s.list()[0].get('task_action'),'reply')
            for change in [dict(order=[1,1]),dict(usable=[True]),dict(edit='sk-proj-'+'x'*25),
                           dict(choices=[dict(row['study']['choices'][0],api_key='forbidden'),
                                         row['study']['choices'][1]]),dict(recommended=0),
                           dict(consent=False),dict(control=9),dict(selected=True),dict(selected=0),
                           dict(baseline=9),dict(blind=False)]:
                with self.subTest(change=change),self.assertRaises(Problem) as bad:
                    s.save(dict(row,study=dict(row['study'],**change)),True)
                self.assertEqual(bad.exception.status,400)
            with self.assertRaises(Problem) as bad:
                s.save(dict(row,message='自由输入'),True)
            self.assertEqual(bad.exception.status,400)
            self.assertEqual(len(s.list()),1)

class ReplayTest(unittest.TestCase):
    def test_replay_both_orders_and_distinguish_abstention(self):
        from tools import reply_checks
        results=reply_checks.context_report()
        self.assertEqual(results['answerable']['n'],240)
        self.assertEqual(results['unsupported']['n'],36)
        old=results['answerable']['baseline']
        self.assertEqual(old['correct'],120)
        new=results['answerable']['current']
        self.assertEqual(new['correct']+new['deferred']+new['wrong'],240)
        self.assertGreater(new['correct'],old['correct'])
        self.assertEqual(new['wrong'],0)
        self.assertEqual(results['unsupported']['current']['deferred'],36)
