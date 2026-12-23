import type { AnalyzeResult, Issue } from './types';

export const labels = {
  before_introduced: '미학습',
  unknown: '교재 미확인',
  allowed: '학습 완료',
  custom_allowed: '허용어',
  ignored_nnp: '고유명사',
  ignored_pattern: '검사 제외',
};

export function groupIssues(result: AnalyzeResult) {
  const byLemma = new Map<string, Issue[]>();
  for (const issue of [...result.issues, ...result.allowed]) {
    const key = issue.status + ':' + (issue.lemma || issue.surface);
    const group = byLemma.get(key);
    if (group) group.push(issue);
    else byLemma.set(key, [issue]);
  }
  return Array.from(byLemma, ([key, items]) => ({
    key, items: items.sort((a,b) => a.start - b.start), status: items[0].status,
  }));
}

// Python counts Unicode code points. Browser selection and slicing use UTF-16 offsets.
export function spans(text: string, issues: Issue[], selected?: Issue) {
  const offsets = [0];
  for (const ch of text) offsets.push(offsets[offsets.length - 1] + ch.length);
  return issues.flatMap(issue => {
    let start = offsets[issue.start];
    let end = offsets[issue.end];
    if (start == null || end == null || start >= end) return [];
    const word = issue.surface;
    const match = word ? text.lastIndexOf(word, start) : -1;
    if (match !== -1 && match + word.length > start) {
      start = match;
      end = match + word.length;
    }
    return [{ start, end, issue }];
  }).filter(s => !selected || s.issue === selected ||
    s.end <= offsets[selected.start] || s.start >= offsets[selected.end])
    .sort((a,b) => a.start - b.start || b.end - a.end);
}
