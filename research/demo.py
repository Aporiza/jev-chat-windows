"""Exercise the real schema-2 writer with fictitious inputs under a simulated clock."""
import csv
from itertools import groupby
from random import Random
from types import SimpleNamespace

from core.research import ResearchSession
from .cohort import FORM
from .inference import SEED


def demo_inputs(folder, plan, tasks):
    rng = Random(SEED)
    folder.mkdir()
    config = SimpleNamespace(draft_provider='deepseek', judge_backend='llm',
                             context=10, thinking=False, reply_target=False)
    now = 0
    logs = []
    forms = folder/'forms.csv'
    with forms.open('w',newline='',encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(FORM)
        for _, blocks in groupby(plan,key=lambda r:r['slot']):
            rows = list(blocks)
            s = ResearchSession(folder,clock=lambda:now,wall=lambda:1700000000+now)
            s.start(True,config,rows[0]['order'],task_set=tasks,
                    model_ref='MODEL-0001',revision_ref='REV-0001')
            logs.append(s.path)
            speed = rng.uniform(.8,1.2)
            for condition,trials in groupby(rows,key=lambda r:r['condition']):
                if s.condition != condition:
                    s.set_condition(condition)
                for row in trials:
                    s.begin_trial(row['case_id'])
                    link = {}
                    if condition != 'A':
                        gid = s.begin_generation()
                        now += rng.uniform(.3,3)
                        if rng.random() < .06:
                            s.end_generation(gid,'failed')
                        else:
                            s.end_generation(gid,'ok',2)
                            if condition == 'C' and rng.random() < .35:
                                s.correct('','')
                                gid = s.begin_generation()
                                now += rng.uniform(.3,3)
                                s.end_generation(gid,'ok',2)
                            s.candidate_event('select',gid,0)
                            adopted = rng.random() < .55
                            link = dict(generation_id=gid,candidate_index=0,
                                        suggestion_error=rng.random()<.2,adopted=adopted,
                                        final_content='verbatim' if adopted else 'not_used')
                    now += speed*rng.uniform(8,48)
                    for _ in range(rng.randrange(3)):
                        s.emit('manual_edit')
                    x = rng.random()
                    if x < .04:
                        s.end_trial()
                    else:
                        s.confirm(None if x < .09 else x > .29,**link)
                writer.writerow([s.session,condition]+[rng.randint(1,5) for _ in range(10)]
                                +[rng.randrange(10,95,5) for _ in range(6)]
                                +[rng.randint(1,7),rng.randint(1,7) if condition != 'A' else ''])
            s.stop()
            if s.error:
                raise OSError('demo log write failed')
    return logs,forms
