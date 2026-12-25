USE alto_portal;

INSERT INTO services (brand, slug, name, description, base_price_tzs, turnaround_days, is_active)
VALUES
    ('ALTO_APPLICATIONS', 'nida-application-support', 'NIDA Application & Correction Support', 'Document checklist review, form preparation, and application guidance.', 15000.00, 3, 1),
    ('ALTO_APPLICATIONS', 'birth-death-cert-amendment', 'Birth / Death Certificate Amendment', 'Preparation and verification support for civil registration updates.', 25000.00, 5, 1),
    ('ALTO_APPLICATIONS', 'university-loan-HESLB', 'University & Student Loan Applications', 'Application submission support, attachment checks, and deadline tracking.', 20000.00, 4, 1),
    ('ALTO_APPLICATIONS', 'cv-job-application', 'CV Writing & Job Application Pack', 'ATS-friendly CV formatting, cover letter drafting, and portal prep.', 15000.00, 2, 1),
    ('ALGRAPHICS', 'custom-logo-brand-kit', 'Custom Logo & Brand Identity', 'Primary logo, secondary mark, color palette, and export bundle.', 45000.00, 4, 1),
    ('ALGRAPHICS', 'promotional-poster-flyer', 'Promotional Poster / Event Flyer', 'Print-ready and social-ready campaign artwork.', 20000.00, 2, 1),
    ('ALGRAPHICS', 'photo-edit-portrait', 'Portrait & Editorial Photo Retouch', 'Lighting correction, background cleanup, and color grading.', 15000.00, 2, 1)
ON DUPLICATE KEY UPDATE
    name = VALUES(name),
    description = VALUES(description),
    base_price_tzs = VALUES(base_price_tzs),
    turnaround_days = VALUES(turnaround_days);
