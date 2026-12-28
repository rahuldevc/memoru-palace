"use client";

import { create } from "zustand";
import {
  api,
  type ChatMessage,
  type ChatSession,
  type PalaceDocument,
  type PalaceRoom,
  type Vault,
} from "@/lib/api";

interface AppStore {
  vaults: Vault[];
  vaultsLoading: boolean;
  documents: Record<number, PalaceDocument[]>;
  documentsLoading: Record<number, boolean>;
  selectedRoom: PalaceRoom | null;
  palaceExpanded: boolean;
  chatVaultId: number | null;
  chatMessages: ChatMessage[];
  chatSessions: ChatSession[];
  chatSessionId: number | null;
  grounded: boolean;
  chatDraft: string;
  loadVaults: () => Promise<void>;
  createVault: (name: string) => Promise<Vault>;
  deleteVault: (vaultId: number) => Promise<void>;
  loadDocuments: (vaultId: number) => Promise<PalaceDocument[]>;
  setDocuments: (vaultId: number, documents: PalaceDocument[]) => void;
  setSelectedRoom: (room: PalaceRoom | null) => void;
  setPalaceExpanded: (expanded: boolean) => void;
  enterChatVault: (vaultId: number) => void;
  setChatMessages: (messages: ChatMessage[]) => void;
  addChatMessage: (message: ChatMessage) => void;
  patchChatMessage: (id: string, patch: Partial<ChatMessage>) => void;
  setChatSessions: (sessions: ChatSession[]) => void;
  setChatSessionId: (id: number | null) => void;
  setGrounded: (grounded: boolean) => void;
  setChatDraft: (draft: string) => void;
  startNewChat: () => void;
}

export const useAppStore = create<AppStore>((set, get) => ({
  vaults: [],
  vaultsLoading: false,
  documents: {},
  documentsLoading: {},
  selectedRoom: null,
  palaceExpanded: false,
  chatVaultId: null,
  chatMessages: [],
  chatSessions: [],
  chatSessionId: null,
  grounded: true,
  chatDraft: "",

  loadVaults: async () => {
    set({ vaultsLoading: true });
    try {
      set({ vaults: await api.listVaults() });
    } finally {
      set({ vaultsLoading: false });
    }
  },

  createVault: async (name) => {
    const vault = await api.createVault(name);
    set({ vaults: [vault, ...get().vaults.filter((item) => item.id !== vault.id)] });
    return vault;
  },

  deleteVault: async (vaultId) => {
    await api.deleteVault(vaultId);
    set((state) => {
      const documents = { ...state.documents };
      delete documents[vaultId];
      return {
        vaults: state.vaults.filter((item) => item.id !== vaultId),
        documents,
        // Drop any chat state still pointing at the palace that no longer exists.
        ...(state.chatVaultId === vaultId
          ? { chatVaultId: null, chatMessages: [], chatSessions: [], chatSessionId: null }
          : {}),
      };
    });
  },

  loadDocuments: async (vaultId) => {
    set((state) => ({ documentsLoading: { ...state.documentsLoading, [vaultId]: true } }));
    try {
      const documents = await api.listDocuments(vaultId);
      set((state) => ({ documents: { ...state.documents, [vaultId]: documents } }));
      return documents;
    } finally {
      set((state) => ({ documentsLoading: { ...state.documentsLoading, [vaultId]: false } }));
    }
  },

  setDocuments: (vaultId, documents) =>
    set((state) => ({ documents: { ...state.documents, [vaultId]: documents } })),
  setSelectedRoom: (selectedRoom) => set({ selectedRoom }),
  setPalaceExpanded: (palaceExpanded) => set({ palaceExpanded }),

  enterChatVault: (vaultId) => {
    if (get().chatVaultId !== vaultId) {
      set({
        chatVaultId: vaultId,
        chatMessages: [],
        chatSessions: [],
        chatSessionId: null,
        grounded: true,
        chatDraft: "",
      });
    }
  },
  setChatMessages: (chatMessages) => set({ chatMessages }),
  addChatMessage: (message) =>
    set((state) => ({ chatMessages: [...state.chatMessages, message] })),
  patchChatMessage: (id, patch) =>
    set((state) => ({
      chatMessages: state.chatMessages.map((message) =>
        message.id === id ? { ...message, ...patch } : message,
      ),
    })),
  setChatSessions: (chatSessions) => set({ chatSessions }),
  setChatSessionId: (chatSessionId) => set({ chatSessionId }),
  setGrounded: (grounded) => set({ grounded }),
  setChatDraft: (chatDraft) => set({ chatDraft }),
  startNewChat: () =>
    set({ chatMessages: [], chatSessionId: null, chatDraft: "" }),
}));
