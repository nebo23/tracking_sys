import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { brandingLogoQuery, brandingQuery } from '@/api/agencySettings';
import { initials } from '@/lib/initials';

export interface AgencyBrand {
  name: string;
  /** A local address for the logo file the API keeps, or null when the profile has none. */
  logo: string | null;
}

/**
 * The agency's own name and logo from its branding profile (016-C), which its client viewers see in
 * place of Connect's (D8 of the entry review of the remaining screens). Connect's colours stay, so
 * contrast and states keep their approved values. Without a profile the viewer sees Connect's logo.
 */
export function useAgencyBrand(agencyId: string, enabled: boolean): AgencyBrand | null {
  const branding = useQuery({ ...brandingQuery(agencyId), enabled: enabled && agencyId !== '', retry: false });
  const profile = enabled ? branding.data : undefined;
  const logo = useQuery({ ...brandingLogoQuery(agencyId, profile?.updated_at), enabled: Boolean(profile?.logo), retry: false });
  // A local address made from the very file the API returned, revoked with it.
  const [made, setMade] = useState<{ file: Blob; url: string } | null>(null);
  useEffect(() => {
    if (!logo.data) return undefined;
    const next = { file: logo.data, url: URL.createObjectURL(logo.data) };
    setMade(next);
    return () => URL.revokeObjectURL(next.url);
  }, [logo.data]);
  if (!profile?.configured || !profile.display_name) return null;
  return { name: profile.display_name, logo: profile.logo && made && made.file === logo.data ? made.url : null };
}

/** The brand in the sidebar: the logo beside the name, which names the link. */
export function BrandWordmark({ brand }: { brand: AgencyBrand }) {
  return (
    <>
      {brand.logo ? <img src={brand.logo} alt="" /> : null}
      <span className="a-brand__name">{brand.name}</span>
    </>
  );
}

/** The brand in a phone's top bar: the logo alone, or the name's initials, named for assistive technology. */
export function BrandMark({ brand }: { brand: AgencyBrand }) {
  if (brand.logo) return <img src={brand.logo} alt={brand.name} className="a-brand__mark" />;
  return (
    <span className="c-avatar c-avatar--org" role="img" aria-label={brand.name}>
      {initials(brand.name)}
    </span>
  );
}
