import { useCallback, useEffect, useRef, useState } from 'react';
import './App.css';
import { api, message, type Catalog } from './bridge';
import AnalyzePanel from './components/AnalyzePanel';
import DictPanel from './components/DictPanel';
import AllowPanel from './components/AllowPanel';
import DataPanel from './components/DataPanel';
import Icon from './components/Icon';
import {useUpdates} from './useUpdates';
import Sidebar from './components/Sidebar';
import {UpdatePrompt, WhatsNew, notesSince} from './components/UpdateDialogs';
import type { Tab } from './types';

async function load(restart = false) {
  const settings = restart ? await api.reload() : await api.init();
  const catalog = await api.catalog();
  const { lessons, levels } = catalog;
  const level = lessons[settings.last_target_level]?.length
    ? settings.last_target_level : levels.find(l => lessons[l.level]?.length)?.level;
  if (!level) throw new Error('검사할 단원이 없습니다. 교재 데이터를 확인해 주세요.');
  const lesson = lessons[level].find(l => l.lesson === settings.last_target_lesson) ?? lessons[level][0];
  return { catalog, version: settings.version, level, lesson: lesson.lesson,
    updatedFrom: settings.updated_from, draft: settings.draft };
}

let startup: ReturnType<typeof load> | undefined;

type State = {catalog: Catalog; version: string; level: string; lesson: string;
  updatedFrom: string; draft: string};

export default function App() {
  const [init, setInit] = useState<State>();
  const [failure, setFailure] = useState('');
  useEffect(() => {
    let active = true;
    let ready = false;
    function observe(request: ReturnType<typeof load>) {
      request.then(value => {
        if (!active || request !== startup) return;
        ready = true;
        setInit(value);
      }).catch(e => {
        if (active && request === startup) setFailure(message(e));
      });
    }
    function recover() {
      if (ready) return;
      setFailure('');
      startup = load(true);
      observe(startup);
    }
    startup ??= load();
    observe(startup);
    // A failed startup never mounted Workspace, so it needs its own reload listener.
    import.meta.hot?.on('kvocab:python', recover);
    return () => {
      active = false;
      import.meta.hot?.off('kvocab:python', recover);
    };
  }, []);

  if (!init) return <main className="splash" role="status">
    {failure ? <><p>{failure}</p><button className="solid" onClick={() => location.reload()}>다시 연결</button></>
      : <><span className="spinner" />교재 어휘를 준비하고 있어요.</>}
  </main>;
  return <Workspace init={init} />;
}

function Workspace({init}: {init: State}) {
  const [tab, setTab] = useState<Tab>('analyze');
  const [level, setLevel] = useState(init.level);
  const [lesson, setLesson] = useState(init.lesson);
  const [morph, setMorph] = useState(true);
  const [dictQuery, setDictQuery] = useState('');
  const [revision, refresh] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const text = useRef(init.draft);
  const busyNow = useRef(false);
  busyNow.current = busy;
  const updater = useUpdates({
    working: useCallback(() => busyNow.current || !!text.current.trim()
      || !!document.querySelector('dialog[open]'), []),
    draft: useCallback(() => text.current, []),
  });
  const [news, setNews] = useState(() => notesSince(init.updatedFrom, init.version).length > 0);

  useEffect(() => {
    // The restored text now lives in the editor, so the copy on disk is no longer needed.
    if (init.draft) api.saveDraft('').catch(e => setError(message(e)));
    if (init.updatedFrom && !news) api.ackVersion().catch(() => {});
  }, []);

  function closeNews() {
    setNews(false);
    api.ackVersion().catch(() => {});
  }

  useEffect(() => {
    if (!import.meta.hot) return;
    const reload = () => {
      api.reload().then(() => {
        setError('');
        refresh(n => n + 1);
      }).catch(e => setError(message(e)));
    };
    import.meta.hot.on('kvocab:python', reload);
    return () => { import.meta.hot?.off('kvocab:python', reload); };
  }, []);

  function changeTarget(book: string, unit: string) {
    setLevel(book);
    setLesson(unit);
    setError('');
    api.saveTarget(book, unit).catch(e => setError(message(e)));
  }

  return <div className="app">
    <Sidebar tab={tab} setTab={setTab} level={level} lesson={lesson} catalog={init.catalog}
      busy={busy} morph={morph} setMorph={setMorph} changeTarget={changeTarget}
      update={updater.state.phase === 'ready' ? updater.state.version : ''} openUpdate={updater.open}/>
    <main>
      {error && <div className="notice" role="alert">{error}
        <button aria-label="알림 닫기" onClick={() => setError('')}><Icon name="close"/></button>
      </div>}
      <div className="workspace" hidden={tab !== 'analyze'}>
        <AnalyzePanel level={level} lesson={lesson} morph={morph} revision={revision}
          initialText={init.draft} onText={value => {text.current = value;}}
          onLookup={word => {setDictQuery(word); setTab('dict');}} setBusy={setBusy}/>
      </div>
      {tab === 'dict' && <DictPanel level={level} lesson={lesson}
        initialQuery={dictQuery} onQuery={setDictQuery} />}
      {tab === 'allow' && <AllowPanel onChange={() => refresh(n => n+1)}/>}
      {tab === 'data' && <DataPanel updater={updater} version={init.version} setBusy={setBusy}
        onChange={() => refresh(n => n+1)}/>}
    </main>
    {news ? <WhatsNew from={init.updatedFrom} version={init.version} onClose={closeNews}/>
      : updater.prompt && <UpdatePrompt updater={updater} version={init.version}/>}
  </div>;
}
