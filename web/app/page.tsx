import { redirect } from "next/navigation";
import { Header } from "@/components/Header";
import { Workspace } from "@/components/Workspace";
import { getSession } from "@/lib/auth/session";

export default async function Home() {
  const session = await getSession();
  if (!session) redirect("/login");
  return (
    <div className="flex h-dvh flex-col">
      <Header user={session.user} />
      <Workspace />
    </div>
  );
}
