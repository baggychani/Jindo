import {useState, useEffect, useRef} from 'react';
import {api, message} from '../bridge';
import type {AllowlistItem} from '../types';
import Icon from './Icon';

function normalize(value: string) {
  return value.normalize('NFC').trim().toLowerCase();
}

function memo(item: AllowlistItem) {
  return item.is_protected ? '교재 등장인물' : item.note ?? '';
}

export default function AllowPanel({onChange}: {onChange: () => void}) {
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);
  const addButton = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [text, setText] = useState('');
  const [note, setNote] = useState('');
  const [items, setItems] = useState<AllowlistItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api.allowlist().then(rows => {if (active) {setItems(rows); setLoaded(true);}})
      .catch(e => {if (active) setError(message(e));});
    return () => {active = false;};
  }, []);
  function search(value: string) {
    setQuery(value);
    if (list.current) list.current.scrollTop = 0;
  }
  function closeForm() {
    setAdding(false);
    setText('');
    setNote('');
    setError('');
    addButton.current?.focus();
  }
  async function update(item?: AllowlistItem) {
    if (busy || (!item && !text.trim())) return;
    if (!item && items.some(i => normalize(i.text) === normalize(text))) {
      setError(`‘${text.trim()}’은(는) 이미 목록에 있어요.`);
      return;
    }
    if (item && !window.confirm('‘' + item.text + '’을(를) 허용어에서 삭제할까요?')) return;
    setBusy(true);
    setError('');
    try {
      if (item) await api.remove(item.id);
      else {
        await api.add(text.trim(), note.trim());
        search('');
        closeForm();
      }
      onChange();
      setItems(await api.allowlist());
      setLoaded(true);
    } catch (e) { setError(message(e)); }
    finally {setBusy(false);}
  }
  const keyword = normalize(query);
  const matches = items.filter(i => !keyword || normalize(i.text).includes(keyword)
    || normalize(memo(i)).includes(keyword));
  // 직접 추가한 표현을 최근 순서로 먼저 보여 줍니다.
  const rows = [
    ...matches.filter(i => !i.is_protected).sort((a, b) => b.id - a.id),
    ...matches.filter(i => i.is_protected),
  ];
  return <section className="panel">
    <div className="row" role="search">
      <h1>허용어</h1>
      <label className="allow-search">
        <Icon name="search"/>
        <input type="search" aria-label="허용어 검색" placeholder="표현이나 메모 검색"
          value={query} onChange={e => search(e.target.value)}/>
      </label>
      <button ref={addButton} className="outline add-expression" disabled={busy}
        aria-expanded={adding} aria-controls={adding ? 'allow-form' : undefined}
        onClick={() => adding ? closeForm() : setAdding(true)}>
        <Icon name={adding ? 'close' : 'plus'} size={16}/>{adding ? '취소' : '허용어 추가'}
      </button>
    </div>
    {adding && <form className="allow-form" id="allow-form" onSubmit={e => {e.preventDefault(); void update();}}
      onKeyDown={e => {if (e.key === 'Escape' && !e.nativeEvent.isComposing && !busy) closeForm();}}>
      <input autoFocus aria-label="허용할 표현" placeholder="허용할 표현의 원형" value={text}
        disabled={busy} onChange={e => {setText(e.target.value); setError('');}}/>
      <input aria-label="메모" placeholder="메모 (선택)" value={note}
        disabled={busy} onChange={e => setNote(e.target.value)}/>
      <button disabled={!text.trim() || busy} className="solid">추가</button>
      <small>모든 지문에서 허용해요.</small>
    </form>}
    {error && <p className="list-message" role="alert">{error}</p>}
    <div className="scroll list-scroll" ref={list}>
      <table className="list allow-list">
        <thead><tr><th>표현 <small role="status">{loaded && `${rows.length.toLocaleString()}개`}</small></th><th>메모</th><th aria-label="삭제"/></tr></thead>
        <tbody>{rows.map(i => <tr key={i.id}>
          <td>{i.text}</td>
          <td>{memo(i)}</td>
          <td>{!i.is_protected && <button disabled={busy} aria-label={`${i.text} 삭제`} onClick={() => update(i)}>삭제</button>}</td>
        </tr>)}</tbody>
      </table>
      {loaded && !rows.length && <p className="list-message">{keyword ? '일치하는 표현이 없어요.' : '허용어가 없어요.'}</p>}
    </div>
  </section>;
}
