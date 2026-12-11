import { WorkspaceShell } from "@/features/session/WorkspaceShell";

export default function WorkspaceLayout({ children }: LayoutProps<"/">) {
  return <WorkspaceShell>{children}</WorkspaceShell>;
}
