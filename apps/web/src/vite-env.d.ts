/// <reference types="vite/client" />

import type { MeshShareBridge } from "@meshshare/shared";

declare global {
  interface Window {
    /** Present only when the UI runs inside the Electron desktop shell. */
    meshshare?: MeshShareBridge;
  }
}

export {};
