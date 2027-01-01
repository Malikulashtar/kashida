const S = ({ d, f }: { d: string; f?: string }) => <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" aria-hidden>{<path d={d} />}{f && <path d={f} fill="currentColor" stroke="none" />}</svg>;
export const I = {
  undo: <S d="M6.500 3L3 6.500 6.500 10M3 6.500h7.500a4.200 4.200 0 010 8.500H7" />,
  redo: <S d="M11.500 3L15 6.500 11.500 10M15 6.500H7.500a4.200 4.200 0 000 8.500H11" />,
};
