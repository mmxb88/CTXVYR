"""L14-D: actual local experimental BPE counts, not vendor billing tokens."""
import hashlib
import io
import json
import unittest

import sentencepiece as sp

from aco.journal import canonical, digest
from aco.model_adapter import ExchangeCaps, prepare
from aco.sdk import CognitiveSession
from tests.test_diverse_context import DiverseContextTests as Fixture
from tests.test_journal import T


def tokenizer(size):
    # Fixed independent training text; no benchmark history or output is used.
    corpus = [canonical(dict(number=i, label=label, text=text, enabled=bool(i % 2)))
              for i in range(64) for label, text in (
                  ('document', 'A record with an identifier and a date.'),
                  ('review', 'Vérifier la cohérence des informations et les preuves.'),
                  ('operation', 'The request must preserve all required constraints.'),
                  ('status', 'Une décision ne constitue pas une preuve de vérité.'))]
    model = io.BytesIO()
    sp.SentencePieceTrainer.train(sentence_iterator=iter(corpus), model_writer=model,
        model_type='bpe', vocab_size=size, hard_vocab_limit=False, byte_fallback=True,
        normalization_rule_name='identity', remove_extra_whitespaces=False,
        add_dummy_prefix=False, shuffle_input_sentence=False, num_threads=1, minloglevel=2)
    raw = model.getvalue()
    return sp.SentencePieceProcessor(model_proto=raw), hashlib.sha256(raw).hexdigest()


def baseline(request, entries):
    messages = json.loads(request.body)['messages']
    data = json.loads(messages[1]['content'])
    data.pop('request_id')
    # Keep the question, system instruction, and source identity identical.
    # Full history/current are distinct representations, not equivalent prompts.
    context = data['context']
    data['context'] = dict(project=context['project'], checkpoint=context['checkpoint'],
                           cursor=context['cursor'], as_of=context['as_of'], entries=entries)
    messages[1]['content'] = canonical(dict(request_id=digest(data), **data))
    return messages


def counts(processor, messages):
    contents = [m['content'] for m in messages]
    pieces = [processor.encode(s, out_type=int) for s in contents]
    if any(processor.decode(p) != s for p, s in zip(pieces, contents)):
        raise AssertionError('tokenizer roundtrip mismatch')
    return sum(map(len, pieces))


class TokenMeasurementTests(unittest.TestCase):
    setUp = Fixture.setUp
    make = Fixture.make
    stage = Fixture.prepare

    def test_tokenizer_reproducibility(self):
        for size in (512, 1024):
            a, ha = tokenizer(size); b, hb = tokenizer(size)
            self.assertEqual(ha, hb)
            self.assertEqual(a.encode('État  中文  42'), b.encode('État  中文  42'))
            self.assertEqual(a.decode(a.encode('État  中文  42')), 'État  中文  42')

    def measure(self, n):
        j = self.make('A', n); self.stage(j)
        session = CognitiveSession(j, 'fixture', T)
        opts = dict(job='job', task_key='task:b', query='quartz', limit=5,
                    current_caps=self.caps, search_caps=self.sc, retrieval_caps=self.rc,
                    budget_bytes=100000)
        r = prepare(session, self.u, self.path, question='What is the next step?',
                    context_options=opts, caps=ExchangeCaps(100000,10000,5,1000,5))
        messages = json.loads(r.body)['messages']
        context = json.loads(messages[1]['content'])['context']
        self.assertEqual({e['id'] for tier in ('immediate','working','retrieved')
                          for e in context[tier]}, {'p1','o1','c1','a1','b1','fa'})
        state = j.recover(as_of=T)
        for size in (512,1024):
            tok, sha = tokenizer(size)
            compact = counts(tok, messages)
            history = counts(tok, baseline(r, state['history']))
            current = counts(tok, baseline(r, state['current']))
            self.assertGreater(history, compact)
            self.assertGreater(current, compact)
            print('L14-D', canonical(dict(vocab=tok.vocab_size(), model_sha256=sha,
                live_keys=n+7, history_tokens=history, current_tokens=current,
                selected_tokens=compact)), flush=True)
        self.assertEqual(state,j.recover(as_of=T))

    def test_135_live_keys(self): self.measure(128)
    def test_1031_live_keys(self): self.measure(1024)
