import {useEffect, useMemo, useState} from 'react';
import {api, message} from '../bridge';
import type {LexemeSearchResult} from '../types';
import Icon from './Icon';

interface Props {
  level: string;
  lesson: string;
  initialQuery: string;
  onQuery: (query: string) => void;
}

function place(level: unknown, lesson: unknown, page: unknown) {
  return `${level} ${lesson}${page ? ` · ${page}쪽` : ''}`;
}

function verdictClass(label: string) {
  return label.includes('이릅') ? 'before_introduced' : label ? '' : 'unknown';
}

export default function DictPanel({level, lesson, initialQuery, onQuery}: Props) {
  const [input, setInput] = useState(initialQuery);
  const [rows, setRows] = useState<LexemeSearchResult[]>([]);
  const [limit, setLimit] = useState(100);
  const [sort, setSort] = useState('match');
  const [status, setStatus] = useState('');
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    setLimit(100);
    setStatus('검색 중…');
    api.search(initialQuery,level,lesson).then(items => {
      if (!active) return;
      setRows(items);
      setStatus(items.length ? '' : '일치하는 표현이 없어요.');
    }).catch(e => { if (active) setStatus(message(e)); });
    return () => {active = false;};
  }, [level,lesson,initialQuery,retry]);

  const sorted = useMemo(() => {
    if (sort === 'unit') return [...rows].sort((a,b) => (a.first_order_index ?? Infinity) - (b.first_order_index ?? Infinity));
    if (sort === 'abc') return [...rows].sort((a,b) => a.lemma.localeCompare(b.lemma, 'ko'));
    return rows;
  }, [rows, sort]);

  return <section className="panel">
    <form className="row" onSubmit={e => {
      e.preventDefault();
      onQuery(input.trim());
      setRetry(n => n+1);
    }}>
      <h1>어휘 사전</h1>
      <input type="search" aria-label="사전 검색어" placeholder="표현을 쉼표로 구분해서 검색하세요. 예) 전화, 가다"
        value={input} onChange={e => setInput(e.target.value)} />
      <button className="solid"><Icon name="search"/>검색</button>
      <div className="sort" role="group" aria-label="정렬">
        {[['match','기본 순서'],['abc','가나다순'],['unit','진도순']].map(([key,label]) =>
          <button key={key} type="button" aria-pressed={sort === key}
            onClick={() => { setSort(key); setLimit(100); }}>{label}</button>)}
      </div>
    </form>
    {status ? <p role="status">{status}</p> : <div className="scroll list-scroll" key={initialQuery + level + lesson + sort}>
      <table className="list dict-list">
        <thead><tr><th>표현 <small>{rows.length.toLocaleString()}개</small></th><th>진도 기준</th><th>뜻</th><th>교재에서 처음 나오는 곳</th></tr></thead>
        <tbody>{sorted.slice(0,limit).map(r => {
          const first = place(r.first_level, r.first_lesson, r.first_page);
          const others = r.occurrences.map(o => place(o.level, o.lesson, o.page)).filter(o => o !== first);
          return <tr key={r.normalized_lemma} className={verdictClass(r.verdict_label_ko)}>
            <td>{r.lemma}{r.equivalent_forms.length > 0 && <small>{r.equivalent_forms.join(', ')}</small>}</td>
            <td><span className="verdict">{r.verdict_label_ko || '미확인'}</span></td>
            <td>{r.gloss_ko || r.gloss_en || '—'}</td>
            <td>{first}{others.length > 0 && <small>{others.join(', ')}</small>}</td>
          </tr>;
        })}</tbody>
      </table>
      {rows.length > limit && <button className="more" onClick={() => setLimit(n => n+100)}>다음 100개 보기</button>}
    </div>}
  </section>;
}
