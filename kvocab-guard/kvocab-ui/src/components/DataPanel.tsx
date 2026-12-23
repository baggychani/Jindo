import {useEffect, useRef, useState} from 'react';
import {api, message} from '../bridge';
import type {UpdateControls} from '../useUpdates';
import Icon from './Icon';

interface Props {
  onChange: () => void;
  setBusy: (value: boolean) => void;
  version: string;
  updater: UpdateControls;
}

export default function DataPanel({onChange, setBusy, version, updater}: Props) {
  const [counts, setCounts] = useState<Record<string,number>>();
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  useEffect(() => {
    api.counts().then(setCounts).catch(e => setStatus(message(e)));
  }, []);

  async function apply(file?: File) {
    if (loading) return;
    if (!file && !window.confirm('직접 가져온 어휘를 삭제하고 기본 교재 어휘로 되돌릴까요? 허용어는 유지됩니다.')) return;
    setBusy(true);
    setLoading(true);
    setStatus('어휘 데이터를 불러오고 있어요.');
    try {
      if (file) {
        const {stats} = await api.import(file);
        setStatus('어휘 ' + stats.imported_lexemes + '개를 가져왔어요. ' + (stats.warnings?.join(' ') || ''));
      } else {
        await api.seed();
        setStatus('기본 어휘로 복원했어요.');
      }
      onChange();
      setCounts(await api.counts());
    } catch (e) {setStatus(message(e));}
    finally {setBusy(false);setLoading(false);}
  }

  const {state, check, install} = updater;
  const dev = state.mode === 'dev';
  const percent = state.total ? Math.floor(state.received * 100 / state.total) : 0;
  const description = {
    idle: dev ? '로컬 코드를 실행 중입니다. 배포 버전만 확인할 수 있어요.' : '새 버전을 자동으로 확인합니다.',
    checking: '새 버전을 확인하고 있어요.',
    current: dev ? '현재 코드보다 새로운 정식판이 없습니다.' : '최신 버전을 사용 중입니다.',
    available: 'v' + state.version + (dev ? ' 정식판이 있습니다. 로컬 코드는 유지됩니다.' : ' 다운로드 준비 중'),
    downloading: 'v' + state.version + ' 다운로드 중 · ' + percent + '%',
    ready: 'v' + state.version + ' 준비 완료 · 앱을 닫을 때 설치됩니다.',
    installing: '설치를 위해 앱을 종료하고 있어요.',
    error: state.error,
  }[state.phase];

  return <section className="panel settings">
    <div className="row"><h1>교재 데이터</h1>
      {counts && <span>교재 {counts.levels}권 · 단원 {counts.lessons}개 · 어휘 {counts.lexemes.toLocaleString()}개</span>}
    </div>
    <div className="scroll">
      <div className="setting">
        <Icon name="folder" size={22}/>
        <div><h2>어휘 추가</h2><p>기본 어휘 목록과 같은 형식의 엑셀 파일을 선택하세요.</p></div>
        <input type="file" accept=".xlsx" hidden ref={picker} onChange={e => {
          const file = e.target.files?.[0];
          if (file) void apply(file);
          e.target.value = '';
        }}/>
        <button disabled={loading} className="outline" onClick={() => picker.current?.click()}>XLSX 가져오기</button>
      </div>
      <div className="setting">
        <Icon name="data" size={22}/>
        <div><h2>기본 데이터 복원</h2><p>직접 가져온 어휘는 삭제되고 허용어는 유지됩니다.</p></div>
        <button disabled={loading} className="outline" onClick={() => apply()}>기본 어휘로 복원</button>
      </div>
      {status && <p role="status">{status}</p>}
      <div className="setting">
        <Icon name="download" size={22}/>
        <div>
          <h2>{document.title} <span>v{version} · {dev ? '개발용' : state.mode === 'portable' ? '포터블' : '설치형'}</span></h2>
          <p role="status">{description}</p>
          {state.phase === 'downloading' && <progress aria-label="새 버전 다운로드" max="100" value={percent}/>}
        </div>
        {state.phase === 'ready'
          ? <button className="solid" disabled={loading} onClick={() => {
            if (window.confirm('지금 업데이트를 설치하고 다시 시작할까요? 작성 중인 지문은 저장되지 않습니다.')) void install();
          }}><Icon name="download"/>지금 설치하고 다시 시작</button>
          : <button className="outline" disabled={loading || ['checking','downloading','installing'].includes(state.phase)}
            onClick={check}><Icon name="refresh"/>{state.phase === 'error' ? '다시 확인' : '새 버전 확인'}</button>}
      </div>
    </div>
  </section>;
}
