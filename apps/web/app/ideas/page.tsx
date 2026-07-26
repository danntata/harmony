import { redirect } from "next/navigation";

/* Ideas was absorbed into /journey during the Harmony OS rebuild — the two answered
   the same question. The route is kept so existing links and bookmarks
   resolve rather than 404. */
export default function Page() {
  redirect("/journey");
}
