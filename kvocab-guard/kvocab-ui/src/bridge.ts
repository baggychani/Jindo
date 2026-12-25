import { invoke, isTauri } from '@tauri-apps/api/core';
import type {
  AnalyzeRequest, AnalyzeResult, AllowlistItem, LevelInfo, LessonInfo, LexemeSearchResult,
} from './types';

export interface Catalog {
  levels: LevelInfo[];
  lessons: Record<string, LessonInfo[]>;
}
export interface Settings {
  last_target_level: string;
  last_target_lesson: string;
  version: string;
  updated_from: string;
  draft: string;
}

async function rpc<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  if (isTauri()) return invoke<T>('kvocab_rpc', { method, params });
  if (!import.meta.env.DEV) throw new Error('데스크톱 앱에서 열어 주세요.');
  const response = await fetch('/_kvocab', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method, params }),
  });
  if (!response.ok) throw new Error('분석기에 연결할 수 없습니다.');
  const reply = await response.json();
  if (!reply.ok) throw new Error(reply.error);
  return reply.data;
}

export type UpdateState = {
  phase: 'idle' | 'checking' | 'current' | 'available' | 'downloading' | 'ready' | 'installing' | 'error';
  version: string;
  summary: string;
  received: number;
  total: number;
  error: string;
  mode: 'installed' | 'portable' | 'dev';
};

export const updates = {
  check: () => rpc<UpdateState>('update_check'),
  status: () => rpc<UpdateState>('update_status'),
  download: () => rpc<UpdateState>('update_download'),
  install: () => rpc<UpdateState>('update_install'),
  onExit: () => rpc<UpdateState>('update_on_exit'),
};

async function upload(file: File) {
  if (file.size > 32 * 1024 * 1024) throw new Error('32MB 이하의 파일을 선택해 주세요.');
  const content_base64 = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('파일을 읽을 수 없습니다.'));
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.readAsDataURL(file);
  });
  return { filename: file.name, content_base64 };
}

export const api = {
  init: () => rpc<Settings>('init'),
  reload: () => rpc<Settings>(isTauri() ? 'reload_engine' : 'init'),
  catalog: () => rpc<Catalog>('list_levels_and_lessons'),
  saveTarget: (level: string, lesson: string) => rpc('save_target', { level, lesson }),
  saveDraft: (text: string) => rpc('save_draft', { text }),
  ackVersion: () => rpc('ack_version'),
  analyze: (request: AnalyzeRequest) => rpc<AnalyzeResult>('analyze_text', {
    request_json: JSON.stringify(request),
  }),
  search: (query: string, target_level: string, target_lesson: string) =>
    rpc<LexemeSearchResult[]>('search_dictionary', { query, target_level, target_lesson }),
  allowlist: () => rpc<AllowlistItem[]>('get_allowlist'),
  add: (text: string, note?: string) => rpc('add_to_allowlist', {text, note}),
  remove: (item_id: number) => rpc('remove_from_allowlist', {item_id}),
  extract: async (file: File) => rpc<{text: string; message: string | null}>(
    'extract_document_upload', await upload(file)),
  import: async (file: File) => rpc<{stats: {imported_lexemes: number; warnings: string[]}}>(
    'import_vocabulary_upload', await upload(file)),
  seed: () => rpc('run_seed'),
  counts: () => rpc<Record<string, number>>('get_db_counts'),
};

export function message(error: unknown) {
  const text = error instanceof Error ? error.message : String(error);
  if (text.includes('unable to open database file')) return '어휘 데이터 파일을 열 수 없습니다. 저장 위치와 쓰기 권한을 확인하세요.';
  if (text.includes('database is locked')) return '어휘 데이터를 다른 작업에서 사용하고 있습니다. 잠시 후 다시 연결해 주세요.';
  return text.split('\n').find(line => line.trim() && !line.startsWith('(Background on this error')) || '다시 시도해 주세요.';
}
