import { notFound } from "next/navigation";
import { Preview } from "./Preview";

// Dev-only gallery of every card rendered from fixtures, without the agent.
export const metadata = { title: "Card preview · Case Intelligence" };

export default function DevPreviewPage() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Preview />;
}
