import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";
import { SIGNED_OUT_EVENT } from "./lib/http";
import { applyTheme } from "./lib/theme";

applyTheme();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 5_000,
    },
  },
});

// The session ended (signed out elsewhere, account disabled): re-check who we are, which leads
// back to the sign-in page.
window.addEventListener(SIGNED_OUT_EVENT, () => {
  void queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
});

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element #root not found");

createRoot(rootElement).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
