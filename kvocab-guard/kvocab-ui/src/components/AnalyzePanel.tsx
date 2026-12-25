import {useLayoutEffect, useMemo, useRef, useState} from 'react';
import {api, message} from '../bridge';
import type {AnalyzeResult, Issue} from '../types';
import {groupIssues, labels, spans} from '../review';
import Icon from './Icon';

interface Props {
  level: string;
  lesson: string;
  morph: boolean;
  revision: number;
  initialText: string;
  onText: (value: string) => void;
  setBusy: (value: boolean) => void;
  onLookup: (lemma: string) => void;
}

const sample = '어제 친구와 같이 시장에 갔어요.\n시장에서 과일을 사고 떡볶이를 먹었어요.\n\n오늘은 감기에 걸려서 학교에 안 갔어요.\n제 친구도 감기에 걸렸어요.';
type Filter = 'review' | 'before_introduced' | 'unknown' | 'learned';

function overlay(text: string, issues: Issue[], selected?: Issue) {
  const parts = [];
  let cursor = 0;
  const marks = selected && !issues.includes(selected) ? [...issues, selected] : issues;
  for (const {start, end, issue} of spans(text, marks, selected)) {
    if (start < cursor) continue;
    parts.push(text.slice(cursor, start));
    parts.push(<mark key={start} className={issue.status} data-active={issue === selected}>
      {text.slice(start,end)}
    </mark>);
    cursor = end;
  }
  parts.push(text.slice(cursor) + '\n');
  return parts;
}

export default function AnalyzePanel({level, lesson, morph, revision, initialText, onText, setBusy, onLookup}: Props) {
  const [text, setText] = useState(initialText);
  const [fileName, setFileName] = useState('');
  const [result, setResult] = useState<AnalyzeResult | null>(null);
  const [filter, setFilter] = useState<Filter>('review');
  const [selected, select] = useState<Issue>();
  const [pending, setPending] = useState('');
  const [notice, setNotice] = useState('');
  const mirror = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const groups = useMemo(() => result ? groupIssues(result) : [], [result]);
  const early = groups.filter(g => g.status === 'before_introduced');
  const unknown = groups.filter(g => g.status === 'unknown');
  const learned = groups.filter(g => g.status === 'allowed' || g.status === 'custom_allowed');
  const filters = [
    ['review', '검토', [...early, ...unknown]], ['before_introduced', '미학습', early],
    ['unknown', '교재 미확인', unknown], ['learned', '사용 가능', learned],
  ] as const;
  const shown = filters.find(f => f[0] === filter)![2];
  const highlighted = useMemo(() => result && overlay(text, result.issues, selected), [text, result, selected]);

  function reset() {
    setResult(null);
    select(undefined);
    setNotice('');
  }
  useLayoutEffect(() => onText(text), [text]);
  useLayoutEffect(reset, [level, lesson, morph, revision]);
  useLayoutEffect(() => {
    const box = editor.current!;
    const layer = mirror.current!;
    const active = layer.querySelector<HTMLElement>('mark[data-active="true"]');
    if (active) box.scrollTop = active.offsetTop - box.clientHeight / 2;
    layer.scrollTop = box.scrollTop;
  }, [highlighted]);

  async function run(label: string, fn: () => Promise<void>) {
    if (pending) return;
    setPending(label);
    setBusy(true);
    setNotice('');
    try { await fn(); }
    catch (e) { setNotice(message(e)); }
    finally { setBusy(false); setPending(''); }
  }

  async function analyze() {
    reset();
    const next = await api.analyze({text, target_level: level, target_lesson: lesson, use_morph: morph});
    setResult(next);
    setFilter('review');
  }

  function check() {
    if (text.trim()) void run('검사 중…', analyze);
  }

  function replace(value: string, name = '') {
    setText(value);
    setFileName(name);
    reset();
    editor.current?.focus();
  }

  function open(file?: File) {
    if (!file || (text && !window.confirm('지금 편집 중인 지문을 파일 내용으로 바꿀까요?'))) return;
    void run('읽는 중…', async () => {
      const doc = await api.extract(file);
      if (!doc.text.trim()) throw new Error(doc.message || '문서에서 글을 찾지 못했어요.');
      replace(doc.text.replace(/\r\n?/g, '\n'), file.name);
      if (doc.message) setNotice(doc.message);
    });
  }

  function allow(issue: Issue) {
    if (!window.confirm('‘' + issue.lemma + '’을 모든 지문에서 허용할까요? 허용어 메뉴에서 취소할 수 있어요.')) return;
    void run('반영 중…', async () => {
      await api.add(issue.lemma, level + ' ' + lesson + ' · ' + issue.surface);
      await analyze();
    });
  }

  async function copy(value: string) {
    try { await navigator.clipboard.writeText(value); setNotice('클립보드에 복사했어요.'); }
    catch { setNotice('복사할 수 없어요. 텍스트를 선택하고 Ctrl+C를 눌러 주세요.'); }
  }

  return <>
    <section className="sheet">
      <div className="tools">
        <h1><Icon name="file" size={20}/>{fileName || '지문'}</h1>
        <input type="file" accept=".txt,.docx,.pdf,.hwp,.hwpx" hidden ref={picker}
          onChange={e => {open(e.target.files?.[0]);e.target.value='';}} />
        <button onClick={() => picker.current?.click()} disabled={!!pending}><Icon name="folder"/>파일 열기</button>
        {text ? <>
          <button onClick={() => copy(text)} title="지문 복사" aria-label="지문 복사"><Icon name="copy"/></button>
          <button disabled={!!pending} title="지문 지우기" aria-label="지문 지우기"
            onClick={() => {if (window.confirm('입력한 지문과 검사 결과를 지울까요?')) replace('');}}>
            <Icon name="trash"/>
          </button>
        </> : <button onClick={() => replace(sample)} disabled={!!pending}><Icon name="sample"/>예문 넣기</button>}
      </div>
      <div className="writing">
        <div className="mirror" aria-hidden="true" ref={mirror}>{highlighted}</div>
        <textarea ref={editor} aria-label="검사할 지문" value={text} readOnly={!!pending}
          spellCheck={false} placeholder="검사할 문장이나 지문을 붙여넣으세요."
          onScroll={e => {mirror.current!.scrollTop = e.currentTarget.scrollTop;}}
          onKeyDown={e => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !e.nativeEvent.isComposing) {
              e.preventDefault();
              check();
            }
          }}
          onChange={e => {setText(e.target.value); reset();}}/>
      </div>
      {notice && <div className="notice" role="status">{notice}
        <button aria-label="닫기" onClick={() => setNotice('')}><Icon name="close"/></button>
      </div>}
      <div className="foot">
        <span>{Array.from(text).length.toLocaleString()}자</span>
        <kbd>Ctrl + Enter</kbd>
        <button className="solid" onClick={check} disabled={!text.trim() || !!pending}>
          {pending ? <span className="spinner"/> : <Icon name="search" size={18}/>}
          {pending || (result ? '다시 검사' : '어휘 검사')}
        </button>
      </div>
    </section>
    <section className="review" aria-label="검사 결과">
      <div className="tools">
        <h2>검사 결과</h2>
        {result && <span className="summary" role="status">검토할 표현 {early.length + unknown.length}개 · 총 {result.summary.issue_count}회</span>}
      </div>
      {!result ? <div className="waiting">
        {pending ? <span className="spinner"/> : <svg viewBox="0 0 120 104" width="114" fill="none" aria-hidden="true">
          <rect x="15" y="19" width="60" height="74" rx="9" transform="rotate(-12 15 19)" fill="var(--gold)"/>
          <rect x="30" y="9" width="62" height="78" rx="9" fill="white" stroke="#a0b7ec" strokeWidth="2"/>
          <path d="M43 27H78M43 39H70M43 51H56M43 63H53" stroke="#b5c8f6" strokeWidth="4" strokeLinecap="round"/>
          <path d="M90 79L105 94" stroke="var(--blue-ink)" strokeWidth="8" strokeLinecap="round"/>
          <circle cx="78" cy="66" r="20" fill="var(--blue-wash)" stroke="var(--blue)" strokeWidth="5"/>
          <path d="M69 66l6 6 11-12" stroke="var(--blue)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"/>
        </svg>}
        <h3>{pending || '어떤 표현을 아직 안 배웠을까요?'}</h3>
        {!pending && <p>검사하면 뒤 단원에 나오는 표현과<br/>교재 목록에 없는 표현을 따로 보여드려요.</p>}
      </div> : <>
        <div className="filters">
          {filters.map(([key,label,rows]) => <button key={key} aria-pressed={key === filter}
            onClick={() => {setFilter(key);select(undefined);}}>
            {label} <span>{rows.length}</span>
          </button>)}
        </div>
        <div className="issue-list">
          {!shown.length && <div className="waiting"><Icon name="check" size={32}/>
            <h3>{filter === 'review' ? '검토할 표현이 없어요.' : '해당하는 표현이 없어요.'}</h3>
          </div>}
          {shown.map(({key,items,status}) => {
            const index = selected ? items.indexOf(selected) : -1;
            const active = index !== -1;
            const item = items[active ? index : 0];
            return <article className={'issue ' + status} key={key} data-open={active}>
              <button className="issue-row" aria-expanded={active} onClick={() => select(active ? undefined : item)}>
                <span className="word">{item.lemma || item.surface}
                  {items.length > 1 && <small>{items.length}회</small>}
                  <span className="location">{item.first_level
                    ? [item.first_level, item.first_lesson, item.first_page && '· ' + item.first_page + '쪽'].filter(Boolean).join(' ')
                    : item.reason}</span>
                </span>
                <span className="verdict">{labels[status]}</span>
                <Icon name="down"/>
              </button>
              {active && <div className="detail">
                {item.equivalent_lemma && <p>같은 표현 · {item.equivalent_lemma}</p>}
                <div className="example">
                  <span>{item.sentence}</span>
                  {items.length > 1 && <div className="pager">
                    <button aria-label="이전 위치" disabled={!index} onClick={() => select(items[index-1])}><Icon name="back"/></button>
                    {index+1}/{items.length}
                    <button aria-label="다음 위치" disabled={index+1===items.length} onClick={() => select(items[index+1])}><Icon name="next"/></button>
                  </div>}
                </div>
                <div className="links">
                  <button onClick={() => onLookup(item.lemma)}><Icon name="book"/>사전</button>
                  <button onClick={() => copy(item.surface)} title="표현 복사"><Icon name="copy"/>표현</button>
                  <button onClick={() => copy(item.sentence)} title="문장 복사"><Icon name="copy"/>문장</button>
                  {(status === 'unknown' || status === 'before_introduced') &&
                    <button disabled={!!pending} onClick={() => allow(item)}><Icon name="bookmark"/>항상 허용</button>}
                </div>
              </div>}
            </article>;
          })}
        </div>
        <div className="review-note"><Icon name="info" size={16}/>
          {result.summary.max_known_display ? '가장 늦게 나오는 표현 · ' + result.summary.max_known_display : '표현을 선택하면 지문에서 위치를 보여요.'}
        </div>
      </>}
    </section>
  </>;
}
