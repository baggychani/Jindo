import {useEffect, useRef, useState} from 'react';
import {flushSync} from 'react-dom';
import type {Catalog} from '../bridge';
import type {Tab, LessonInfo} from '../types';
import Icon from './Icon';
import jindo from '../../src-tauri/icons/128x128.png';
import jindoFace from '../assets/jindo-face.png';
import './Sidebar.css';

const tabs = [
  ['analyze', '지문 검사', 'pencil'], ['dict', '어휘 사전', 'book'],
  ['allow', '허용어', 'bookmark'], ['data', '데이터', 'data'],
] as const;

const covers = ['1A','1B','2A','2B','3A','3B','4A','4B','5A','5B','6A','6B'];
const collapseKey = 'kvocab.sidebar.collapsed';

interface Props {
  tab: Tab;
  setTab: (tab: Tab) => void;
  catalog: Catalog;
  level: string;
  lesson: string;
  changeTarget: (level: string, lesson: string) => void;
  morph: boolean;
  setMorph: (value: boolean) => void;
  busy: boolean;
  update: string;
  openUpdate: () => void;
}

function Cover({book}: {book: string}) {
  return <span className="volume"><img src={'/covers/' + book + '.jpg'} alt="" draggable={false}/></span>;
}

function Contents({catalog,level,lesson,changeTarget,busy}: Props) {
  const selected = useRef<HTMLButtonElement>(null);
  const chapters = new Map<number, LessonInfo[]>();
  for (const unit of catalog.lessons[level]) {
    const row = chapters.get(unit.unit_no) || [];
    row.push(unit);
    chapters.set(unit.unit_no, row);
  }
  useEffect(() => {
    const button = selected.current;
    if (!button) return;
    // The same list can become visible after expanding the sidebar or opening the dialog.
    const observer = new ResizeObserver(() => button.scrollIntoView({block:'nearest'}));
    observer.observe(button);
    return () => observer.disconnect();
  }, [level,lesson]);
  return <div className="chapters" aria-label="단원 목록">
    {Array.from(chapters, ([id, units]) =>
      <div className="chapter" key={id}>
        <span title={units[0].unit_topic}>{units[0].unit_topic}</span>
        {units.map(u => <button key={u.lesson} disabled={busy} aria-pressed={lesson === u.lesson}
          ref={lesson === u.lesson ? selected : null} title={u.unit_title}
          aria-label={u.lesson + ' ' + u.unit_topic + ' · ' + u.unit_title}
          onClick={() => changeTarget(level, u.lesson)}>{u.lesson}</button>)}
      </div>)}
  </div>;
}

export default function Sidebar(props: Props) {
  const {tab, setTab, catalog, level, lesson, changeTarget, morph, setMorph, busy, update, openUpdate} = props;
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem(collapseKey) === 'true'; }
    catch { return false; }
  });
  const toggleLabel = collapsed ? '펼치기' : '접기';
  const aside = useRef<HTMLElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const wanted = useRef(collapsed);
  async function toggleSidebar() {
    const next = wanted.current = !wanted.current;
    try { localStorage.setItem(collapseKey, String(next)); }
    catch { /* Keep the current session usable when storage is disabled. */ }
    const outer = aside.current!;
    const inner = body.current!;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return setCollapsed(next);
    inner.getAnimations().forEach(a => a.cancel());
    const fade = inner.animate({opacity: 0}, {duration: 70, fill: 'forwards'});
    try { await fade.finished; }
    catch { return; } // 다시 눌러 새 전환이 시작됨
    const from = outer.offsetWidth;
    outer.getAnimations().forEach(a => a.cancel());
    flushSync(() => setCollapsed(next));
    fade.cancel();
    outer.animate([{width: from + 'px'}, {width: inner.offsetWidth + 'px'}],
      {duration: 240, easing: 'cubic-bezier(.3,0,.1,1)'});
    inner.animate({opacity: [0, 1]}, {duration: 200, easing: 'ease-out'});
  }
  const gallery = useRef<HTMLDialogElement>(null);
  const chooser = useRef<HTMLDialogElement>(null);
  const books = catalog.levels.filter(l => catalog.lessons[l.level]?.length);
  const index = books.findIndex(b => b.level === level);
  const current = catalog.lessons[level].find(l => l.lesson === lesson)!;
  const allBooks = [...new Set([...catalog.levels.map(l => l.level), ...covers])];
  function choose(book: string) {
    if (book !== level) changeTarget(book, catalog.lessons[book][0].lesson);
    gallery.current?.close();
  }
  const openGallery = () => gallery.current?.showModal();
  const title = books[index].title_ko;
  return <aside className="sidebar" data-collapsed={collapsed} ref={aside}>
    <div className="side-body" ref={body}>
    <div className="brand">
      <img src={jindo} width="40" height="40" alt="" draggable={false}/>
      <span>진도</span>
      <button className="sidebar-toggle" aria-expanded={!collapsed} aria-controls="study"
        aria-label={'왼쪽 메뉴 ' + toggleLabel} title={'왼쪽 메뉴 ' + toggleLabel} onClick={toggleSidebar}>
        {collapsed
          ? <img src={jindoFace} width="32" height="32" alt="" draggable={false}/>
          : <><Icon name="fold" size={18}/>{toggleLabel}</>}
      </button>
      <button className="mobile-target" disabled={busy} aria-haspopup="dialog"
        aria-label="학습 진도 선택" title="학습 진도 선택" onClick={() => chooser.current?.showModal()}>
        <img src={jindoFace} width="32" height="32" alt="" draggable={false}/>
      </button>
    </div>
    <nav aria-label="주요 메뉴">
      {tabs.map(([key,label,icon]) =>
        <button key={key} aria-current={tab === key ? 'page' : undefined}
          disabled={busy && tab !== key} onClick={() => setTab(key)} title={label}>
          <Icon name={icon} size={18}/><span>{label}</span>
        </button>)}
    </nav>
    <div className="study" id="study">
      <div className="shelf">
        <div className="books">
          {[-1,0,1].map(offset => {
            const book = books[index + offset];
            if (!book) return null;
            return <button key={offset} className="book" data-side={offset}
              disabled={busy} title={offset ? book.title_ko : '모든 교재 보기'}
              aria-label={offset === 0 ? '모든 교재 보기' : offset < 0 ? '이전 교재' : '다음 교재'}
              onClick={() => offset ? choose(book.level) : openGallery()}>
              <Cover book={book.level}/>
            </button>;
          })}
        </div>
        <button className="book-title" onClick={openGallery} disabled={busy} aria-haspopup="dialog">
          {title}<Icon name="grid" size={16}/>
        </button>
      </div>
      <div className="target-title" title={current.unit_title}>
        <span>{lesson}까지</span><span>{current.unit_title}</span>
      </div>
      <Contents {...props}/>
    </div>
    {update && <button className="update-button" disabled={busy} onClick={openUpdate}
      title={update + ' 업데이트'}><span>{update} </span>업데이트</button>}
    <div className="morph-mode">
      <span id="morph-label">형태소 분석</span>
      <button type="button" role="switch" aria-checked={morph} aria-labelledby="morph-label"
        disabled={busy} onClick={() => setMorph(!morph)}>{morph ? 'ON' : 'OFF'}</button>
    </div>
    <dialog className="compact-contents" ref={chooser} aria-label="학습 진도">
      <div className="dialog-title"><button className="book-title" onClick={openGallery}>{title}<Icon name="grid"/></button>
        <button aria-label="진도 닫기" onClick={() => chooser.current?.close()}><Icon name="close"/></button></div>
      <Contents {...props} changeTarget={(l,u) => {changeTarget(l,u); chooser.current?.close();}}/>
    </dialog>
    <dialog className="gallery" ref={gallery} aria-labelledby="gallery-title"
      onClick={e => {if (e.target === gallery.current) gallery.current.close();}}>
      <div className="dialog-title"><h2 id="gallery-title">교재 선택</h2>
        <button aria-label="교재 목록 닫기" onClick={() => gallery.current?.close()}><Icon name="close" size={21}/></button>
      </div>
      <div className="book-grid">
        {allBooks.map(book => {
          const planned = !catalog.lessons[book]?.length;
          return <button key={book} disabled={planned} aria-pressed={level === book} onClick={() => choose(book)}>
            <Cover book={book}/>
            <span>{book === level && <Icon name="check" size={16}/>}{book}{planned && <small>지원 예정</small>}</span>
          </button>;
        })}
      </div>
    </dialog>
    </div>
  </aside>;
}
