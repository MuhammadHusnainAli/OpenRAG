import "@fontsource-variable/hanken-grotesk";
import "@fontsource-variable/source-serif-4";
import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Link, RouterProvider, useRouteError } from "react-router-dom";
import { queryClient } from "./api/queries";
import { ForgotPage, LoginPage, RegisterPage, ResetPage, VerifyPage } from "./pages/AuthPages";
import { ChatPage } from "./pages/ChatPage";
import { Shell } from "./pages/Shell";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/app.css";
import { Button, Empty, Skeleton, ToastProvider } from "./ui";

const AgentsPage = lazy(() => import("./pages/AgentsPage").then((m) => ({ default: m.AgentsPage })));
const AgentPage = lazy(() => import("./pages/AgentPage").then((m) => ({ default: m.AgentPage })));
const AgentChatPage = lazy(() => import("./pages/AgentChatPage").then((m) => ({ default: m.AgentChatPage })));
const PublicAgentPage = lazy(() => import("./pages/PublicAgentPage").then((m) => ({ default: m.PublicAgentPage })));
const LibraryPage = lazy(() => import("./pages/LibraryPage").then((m) => ({ default: m.LibraryPage })));
const AdminPage = lazy(() => import("./pages/AdminPage").then((m) => ({ default: m.AdminPage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));

function Crash() {
  useRouteError();
  return <main className="center"><Empty title="This page stopped working" action={<Button variant="primary" onClick={() => window.location.reload()}>Reload the page</Button>}>Your chats and documents are safe.</Empty></main>;
}
const NotFound = () => <main className="center"><Empty title="Page not found" action={<Link className="btn btn-secondary" to="/">Go to OpenRAG</Link>} /></main>;

const router = createBrowserRouter([
  {
    errorElement: <Crash />,
    children: [
      { path: "/login", element: <LoginPage /> },
      { path: "/register", element: <RegisterPage /> },
      { path: "/forgot-password", element: <ForgotPage /> },
      { path: "/reset-password", element: <ResetPage /> },
      { path: "/verify-email", element: <VerifyPage /> },
      { path: "/a/:slug", element: <PublicAgentPage /> },
      {
        element: <Shell />,
        children: [
          { path: "/", element: <ChatPage /> },
          { path: "/c/:id", element: <ChatPage /> },
          { path: "/agents", element: <AgentsPage /> },
          { path: "/agents/:id", element: <AgentPage /> },
          { path: "/agents/:id/chat/:conversationId?", element: <AgentChatPage /> },
          { path: "/library", element: <LibraryPage /> },
          { path: "/admin", element: <AdminPage /> },
          { path: "/settings", element: <SettingsPage /> },
        ],
      },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <Suspense fallback={<div className="page"><Skeleton /></div>}><RouterProvider router={router} /></Suspense>
        </ToastProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
}
