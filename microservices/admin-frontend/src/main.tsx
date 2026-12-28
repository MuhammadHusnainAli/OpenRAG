import "@fontsource-variable/hanken-grotesk";
import "@fontsource-variable/source-serif-4";
import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { queryClient } from "@openrag/frontend/src/api/queries";
import "@openrag/frontend/src/styles/tokens.css";
import "@openrag/frontend/src/styles/base.css";
import "@openrag/frontend/src/styles/app.css";
import { Button, Empty, ToastProvider } from "@openrag/frontend/src/ui";
import { Portal } from "./Portal";

const Crash = () => (
  <main className="center"><Empty title="This page stopped working" action={<Button variant="primary" onClick={() => window.location.reload()}>Reload the page</Button>}>Nothing was changed.</Empty></main>
);
const router = createBrowserRouter([{ path: "*", element: <Portal />, errorElement: <Crash /> }], { basename: "/admin" });

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ToastProvider><RouterProvider router={router} /></ToastProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
