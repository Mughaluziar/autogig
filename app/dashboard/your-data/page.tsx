import { AccountDataPage } from "@/components/account/account-data-page";

export const metadata = { title: "Your data" };

export default function YourDataPage() {
  return <AccountDataPage settingsHref="/dashboard/account-settings" />;
}
