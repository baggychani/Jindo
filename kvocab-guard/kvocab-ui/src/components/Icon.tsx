const paths = {
  plus: 'M5 12h14M12 5v14',
  fold: 'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2z M9 3v16 M15 5v16',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  refresh: 'M4 11a8 8 0 0 1 14-4l2 2m0-6v6h-6M20 13a8 8 0 0 1-14 4l-2-2m6 0H4v6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  book: 'M3 5q5-2 9 1 4-3 9-1v14q-5-2-9 1-4-3-9-1z M12 6v14',
  text: 'M4 5h16M4 10h12M4 15h16M4 20h8',
  file: 'M6 3h8l5 5v13H6z M14 3v6h5 M9 13h7 M9 17h5',
  folder: 'M3 18V5h6l2 2h8v3M2 19h17l3-9H5z',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
  down: 'm7 10 5 5 5-5',
  back: 'm14 6-6 6 6 6',
  next: 'm10 6 6 6-6 6',
  close: 'M6 6l12 12M6 18 18 6',
  copy: 'M9 8h11v13H9z M15 5V3H4v13h2',
  check: 'm4 12 5 5 11-11',
  bookmark: 'M6 3h12v18l-6-4-6 4z',
  data: 'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0M4 6v12a8 3 0 1 0 16 0V6M4 12a8 3 0 1 0 16 0',
  pencil: 'm4 16 12-12a2 2 0 0 1 4 4L8 20l-5 1z M14 6l4 4',
  sample: 'M4 9v10h10M8 5h5M8 9h2M12 15l1-4 7-7 3 3-7 7z',
  trash: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
  enter: 'M19 5v10H5m5-5-5 5 5 5',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7.5v.5',
};

export default function Icon({name, size=17}: {name: keyof typeof paths; size?: number}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name]} />
  </svg>;
}
