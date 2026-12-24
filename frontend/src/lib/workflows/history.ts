import type { EditorSnapshot } from "./types.ts";

export const MAX_HISTORY_ENTRIES = 50;

export interface EditorHistory {
  past: EditorSnapshot[];
  present: EditorSnapshot;
  future: EditorSnapshot[];
}

function cloneSnapshot(snapshot: EditorSnapshot): EditorSnapshot {
  return {
    nodes: snapshot.nodes.map((node) => ({
      ...node,
      position: { ...node.position },
      data: { ...node.data },
    })),
    edges: snapshot.edges.map((edge) => ({
      ...edge,
      data: edge.data ? { ...edge.data } : undefined,
    })),
  };
}

export function createHistory(initial: EditorSnapshot): EditorHistory {
  return {
    past: [],
    present: cloneSnapshot(initial),
    future: [],
  };
}

export function pushHistory(
  history: EditorHistory,
  next: EditorSnapshot,
  maxEntries: number = MAX_HISTORY_ENTRIES
): EditorHistory {
  const past = [...history.past, cloneSnapshot(history.present)];
  if (past.length > maxEntries) {
    past.splice(0, past.length - maxEntries);
  }
  return {
    past,
    present: cloneSnapshot(next),
    future: [],
  };
}

export function undoHistory(history: EditorHistory): EditorHistory {
  if (history.past.length === 0) return history;
  const previous = history.past[history.past.length - 1];
  return {
    past: history.past.slice(0, -1),
    present: cloneSnapshot(previous),
    future: [cloneSnapshot(history.present), ...history.future].slice(0, MAX_HISTORY_ENTRIES),
  };
}

export function redoHistory(history: EditorHistory): EditorHistory {
  if (history.future.length === 0) return history;
  const [next, ...rest] = history.future;
  return {
    past: [...history.past, cloneSnapshot(history.present)].slice(-MAX_HISTORY_ENTRIES),
    present: cloneSnapshot(next),
    future: rest,
  };
}
