import { useEffect, useState } from 'react';
import './App.css';
import { api, message, type Catalog } from './bridge';
import AnalyzePanel from './components/AnalyzePanel';
import DictPanel from './components/DictPanel';
import AllowPanel from './components/AllowPanel';
import DataPanel from './components/DataPanel';
import Icon from './components/Icon';
import {useUpdates} from './useUpdates';
import Sidebar from './components/Sidebar';
import type { Tab } from './types';

async function load(restart = false) {
  const settings = restart ? await api.reload() : await api.init();
  const catalog = await api.catalog();
  const { lessons, levels } = catalog;
  const level = lessons[settings.last_target_level]?.length
    ? settings.last_target_level : levels.find(l => lessons[l.level]?.length)?.level;
  if (!level) throw new Error('검사할 단원이 없습니다. 교재 데이터를 확인해 주세요.');
  const lesson = lessons[level].find(l => l.lesson === settings.last_target_lesson) ?? lessons[level][0];
  return { catalog, version: settings.version, level, lesson: lesson.lesson };
}

let startup: ReturnType<typeof load> | undefined;

type State = {catalog: Catalog; version: string; level: string; lesson: string};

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
  const updater = useUpdates();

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
      ready={updater.state.phase === 'ready'}/>
    <main>
      {error && <div className="notice" role="alert">{error}
        <button aria-label="알림 닫기" onClick={() => setError('')}><Icon name="close"/></button>
      </div>}
      {tab !== 'data' && updater.state.phase === 'ready' &&
        <div className="update-ready" role="status">
          <Icon name="download"/>v{updater.state.version} 업데이트가 준비됐어요. 앱을 닫으면 설치됩니다.
          <button disabled={busy} onClick={() => setTab('data')}>설치 옵션<Icon name="next"/></button>
        </div>}
      <div className="workspace" hidden={tab !== 'analyze'}>
        <AnalyzePanel level={level} lesson={lesson} morph={morph} revision={revision}
          onLookup={word => {setDictQuery(word); setTab('dict');}} setBusy={setBusy}/>
      </div>
      {tab === 'dict' && <DictPanel level={level} lesson={lesson}
        initialQuery={dictQuery} onQuery={setDictQuery} />}
      {tab === 'allow' && <AllowPanel onChange={() => refresh(n => n+1)}/>}
      {tab === 'data' && <DataPanel updater={updater} version={init.version} setBusy={setBusy}
        onChange={() => refresh(n => n+1)}/>}
    </main>
  </div>;
}
