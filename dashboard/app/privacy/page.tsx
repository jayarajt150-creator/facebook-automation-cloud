import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy Policy — JayWorks Publisher",
  description:
    "Privacy Policy and Data Deletion Instructions for the JayWorks Publisher internal Facebook Page automation app.",
};

export default function PrivacyPolicyPage() {
  return (
    <main className="min-h-screen bg-[#f5f3ee] text-[#171614] px-6 py-14">
      <article className="mx-auto max-w-2xl rounded-2xl border border-[#e3dfd6] bg-white p-8 sm:p-10 shadow-sm">
        <div className="mb-8 flex items-center justify-between border-b border-[#ece8df] pb-5">
          <div>
            <p className="text-xs font-medium uppercase tracking-wider text-[#6e6a62]">
              JayWorks Publisher · Meta App Documentation
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#171614]">
              Privacy Policy &amp; Data Deletion
            </h1>
          </div>
          <Link
            href="/"
            className="text-sm font-medium text-[#2c5282] hover:underline"
          >
            &larr; Dashboard
          </Link>
        </div>

        <p className="text-sm text-[#5c5850]">
          Effective date: December 18, 2026 &middot; Operator: Jayaraj T
          (JayWorks, Calicut, India)
        </p>

        <section className="mt-6 space-y-5 text-[15px] leading-relaxed text-[#2c2a26]">
          <div>
            <h2 className="text-base font-semibold text-[#171614]">
              1. Purpose of This Application
            </h2>
            <p className="mt-1.5">
              <strong>JayWorks Publisher</strong> is a private, internal
              publishing automation tool operated exclusively by Jayaraj T to
              publish scheduled editorial posts directly to the official{" "}
              <strong>JayWorks</strong> Facebook Page via the Meta Graph API.
              It is not offered to the general public and does not accept
              third-party user sign-ups.
            </p>
          </div>

          <div>
            <h2 className="text-base font-semibold text-[#171614]">
              2. Data We Access and Store
            </h2>
            <p className="mt-1.5">
              This application does not collect, sell, rent, or store personal
              data from Facebook visitors or external users. It only uses a
              Business Portfolio System User access token authorized for the
              JayWorks Facebook Page to publish images and captions and to
              record publishing status metadata (post IDs, timestamps, and topic
              titles) in an internal publishing log.
            </p>
          </div>

          <div>
            <h2 className="text-base font-semibold text-[#171614]">
              3. Permissions Used
            </h2>
            <p className="mt-1.5">
              The application uses only the Meta Graph API permissions required
              to verify Page access and publish content to the JayWorks Page (
              <code>pages_manage_posts</code> and{" "}
              <code>pages_read_engagement</code>). No private messages, friend
              lists, or personal user profiles are accessed.
            </p>
          </div>

          <div>
            <h2 className="text-base font-semibold text-[#171614]">
              4. Data Deletion Instructions
            </h2>
            <p className="mt-1.5">
              Because no external user data is collected or stored, there is no
              personal user data to retain. Access to the JayWorks Facebook Page
              can be revoked at any time from Meta Business Settings under{" "}
              <em>System Users</em> or <em>Business Integrations</em>. For any
              privacy or data deletion inquiry, contact the operator through the
              official JayWorks Facebook Page at{" "}
              <a
                href="https://www.facebook.com/jayworks.in"
                className="text-[#2c5282] underline"
                target="_blank"
                rel="noreferrer"
              >
                facebook.com/jayworks.in
              </a>
              .
            </p>
          </div>
        </section>
      </article>
    </main>
  );
}
