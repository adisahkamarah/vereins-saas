/**
 * German UI messages. Kept in one place so further languages can be added later.
 * Backend error codes are mapped to readable text here; unknown codes fall back to a
 * generic message, so internal details are never shown to users.
 */

const errors: Record<string, string> = {
  invalid_credentials: "E-Mail-Adresse oder Passwort ist falsch.",
  mfa_required: "Bitte gib den Code aus deiner Authenticator-App oder einen Backup-Code ein.",
  invalid_code: "Der Code stimmt nicht.",
  mfa_not_enabled: "Die Zwei-Faktor-Anmeldung ist nicht aktiv.",
  mfa_already_enabled: "Die Zwei-Faktor-Anmeldung ist bereits aktiv.",
  email_taken: "Für diese E-Mail-Adresse gibt es bereits ein Konto.",
  not_authenticated: "Bitte melde dich an.",
  no_access_to_organization: "Du hast keinen Zugriff auf diese Organisation.",
  user_not_found: "Zu dieser E-Mail-Adresse gibt es noch kein Konto.",
  already_member: "Diese Person ist bereits Mitglied der Organisation.",
  last_owner: "Die Organisation braucht mindestens einen aktiven Vorstand.",
  unknown_role: "Diese Rolle gibt es nicht.",
  role_exists: "Eine Rolle mit diesem Namen gibt es bereits.",
  role_in_use: "Diese Rolle ist noch Personen zugewiesen.",
  system_role_readonly: "Standardrollen können nicht geändert werden.",
  cannot_grant_unheld_permission: "Du kannst nur Rechte vergeben, die du selbst hast.",
  validation_error: "Bitte prüfe deine Eingaben.",
  too_many_attempts: "Zu viele Versuche. Bitte warte einige Minuten.",
  invalid_or_expired_token: "Der Link ist ungültig oder abgelaufen.",
  invitation_email_mismatch: "Diese Einladung gilt für eine andere E-Mail-Adresse.",
  invitation_pending: "Für diese E-Mail-Adresse gibt es bereits eine offene Einladung.",
  not_found: "Der Eintrag wurde nicht gefunden.",
  member_number_taken: "Diese Mitgliedsnummer ist bereits vergeben.",
  member_number_required: "Die Mitgliedsnummer darf nicht leer sein.",
  unknown_category: "Diese Kategorie gibt es nicht (mehr).",
  category_exists: "Eine Kategorie mit diesem Namen gibt es bereits.",
  invalid_status_change: "Dieser Statuswechsel ist nicht möglich.",
  member_archived: "Archivierte Mitglieder können nicht geändert werden. Bitte zuerst wiederherstellen.",
  only_ended_members_can_be_archived: "Nur beendete Mitgliedschaften können archiviert werden.",
  exit_before_entry: "Das Austrittsdatum liegt vor dem Eintrittsdatum.",
  unknown_department: "Diese Abteilung gibt es nicht (mehr).",
  department_out_of_scope: "Du kannst nur Abteilungen vergeben, für die du zuständig bist.",
  member_would_leave_scope: "Das Mitglied muss mindestens einer deiner Abteilungen angehören.",
  invalid_postal_code: "Bitte gib eine gültige Postleitzahl ein (in Deutschland 5 Ziffern).",
  // CSV import
  csv_file_required: "Bitte wähle eine CSV-Datei (Endung .csv).",
  empty_file: "Die Datei ist leer.",
  no_data_rows: "Die Datei enthält nur eine Kopfzeile und keine Daten.",
  not_a_text_file: "Das ist keine CSV-Textdatei. Bitte in Excel als „CSV (Trennzeichen-getrennt)“ speichern.",
  unsupported_encoding: "Die Zeichenkodierung der Datei wird nicht unterstützt. Bitte als UTF-8 oder aus Excel als CSV speichern.",
  delimiter_not_detected: "Die Spalten konnten nicht erkannt werden. Erlaubte Trennzeichen sind Semikolon, Komma und Tabulator.",
  malformed_csv: "Die Datei ist fehlerhaft aufgebaut (z. B. ein nicht geschlossenes Anführungszeichen).",
  cell_too_long: "Ein Feld der Datei ist zu lang (höchstens 5.000 Zeichen).",
  too_many_rows: "Die Datei hat zu viele Zeilen (höchstens 5.000). Bitte in mehrere Dateien aufteilen.",
  too_many_columns: "Die Datei hat zu viele Spalten (höchstens 60).",
  file_too_large: "Die Datei ist zu groß (höchstens 5 MB).",
  name_fields_required: "Bitte ordne Vorname und Nachname je einer Spalte zu.",
  field_mapped_twice: "Jedes Feld darf nur einer Spalte zugeordnet werden.",
  house_number_needs_street: "Eine Hausnummer-Spalte braucht auch eine Straßen-Spalte.",
  mapping_width_mismatch: "Die Zuordnung passt nicht zur Datei. Bitte lade die Seite neu.",
  import_closed: "Dieser Import ist bereits abgeschlossen oder abgebrochen.",
  mapping_required: "Bitte zuerst die Spalten zuordnen.",
  row_has_errors: "Zeilen mit Fehlern können nicht importiert werden.",
  row_is_certain_duplicate: "Diese Mitgliedsnummer gibt es schon. Die Zeile kann nicht importiert werden.",
  import_purged: "Die Inhalte dieses Imports wurden nach 30 Tagen gelöscht.",
  import_requires_all_members_scope: "Importieren kann nur, wer alle Mitglieder sehen darf.",
};

/** Modules an organisation can switch on or off. Only built modules are listed here. */
export const moduleLabels: Record<string, { label: string; description: string }> = {
  members: {
    label: "Mitgliederverwaltung",
    description: "Mitglieder, Kategorien, Abteilungen und CSV-Import. Beim Ausschalten bleiben alle Daten erhalten.",
  },
};

export function errorMessage(code: string | undefined, status?: number): string {
  if (code && code in errors) return errors[code];
  if (code?.startsWith("missing_permission")) return "Dafür fehlen dir die Rechte.";
  if (code?.startsWith("mfa_required_for")) {
    return "Dieses Recht ist erst mit aktiver Zwei-Faktor-Anmeldung wirksam. Du kannst sie unter „Mein Konto“ einschalten.";
  }
  if (code?.startsWith("module_disabled")) return "Dieses Modul ist für deine Organisation ausgeschaltet.";
  if (status === 403) return "Dafür fehlen dir die Rechte.";
  if (status === 429) return errors.too_many_attempts;
  return "Etwas ist schiefgelaufen. Bitte versuche es erneut.";
}

export const permissionLabels: Record<string, string> = {
  "org.manage": "Organisation verwalten",
  "users.manage": "Benutzer verwalten",
  "roles.read": "Rollen und Benutzer ansehen",
  "roles.manage": "Rollen verwalten",
  "departments.read": "Abteilungen ansehen",
  "departments.manage": "Abteilungen verwalten",
  "audit.read": "Änderungsprotokoll ansehen",
  "members.read": "Mitglieder ansehen",
  "members.manage": "Mitglieder verwalten",
  "members.import": "Mitglieder importieren",
  "finance.read": "Finanzen ansehen",
  "finance.manage": "Finanzen verwalten",
  "compensation.read": "Vergütungen ansehen",
  "compensation.manage": "Vergütungen verwalten",
  "documents.read": "Dokumente ansehen",
  "documents.manage": "Dokumente verwalten",
  "hr.read": "Personal ansehen",
  "hr.manage": "Personal verwalten",
  "hr.absences.approve": "Abwesenheiten genehmigen",
  "hr.pay.read": "Gehälter ansehen (2FA)",
  "hr.pay.manage": "Gehälter verwalten (2FA)",
  "hr.payroll_data": "Lohnabrechnungsdaten (2FA)",
  "hr.health": "Gesundheitsdaten (2FA)",
};

export const legalForms: Record<string, string> = {
  ev: "Eingetragener Verein (e.V.)",
  verein_nicht_eingetragen: "Nicht eingetragener Verein",
  stiftung: "Stiftung",
  einzelunternehmen: "Einzelunternehmen",
  gbr: "GbR",
  ohg: "OHG",
  kg: "KG",
  gmbh: "GmbH",
  ug: "UG (haftungsbeschränkt)",
  gmbh_co_kg: "GmbH & Co. KG",
  eg: "Eingetragene Genossenschaft (eG)",
  ag: "Aktiengesellschaft (AG)",
  partg: "Partnerschaftsgesellschaft",
  kdoer: "Körperschaft des öffentlichen Rechts",
  sonstige: "Sonstige",
};

export const auditActions: Record<string, string> = {
  "organization:create": "Organisation angelegt",
  "organization:update": "Organisation geändert",
  "org_membership:create": "Benutzer hinzugefügt",
  "org_membership:update": "Benutzer geändert",
  "org_membership:departments": "Abteilungen eines Benutzers geändert",
  "department:create": "Abteilung angelegt",
  "department:update": "Abteilung geändert",
  "role:create": "Rolle angelegt",
  "role:update": "Rolle geändert",
  "role:delete": "Rolle gelöscht",
  "invitation:create": "Einladung verschickt",
  "invitation:revoke": "Einladung zurückgezogen",
  "invitation:accept": "Einladung angenommen",
  "member:create": "Mitglied angelegt",
  "member:update": "Mitglied geändert",
  "member:status": "Mitgliedsstatus geändert",
  "member:archive": "Mitglied archiviert",
  "member:unarchive": "Mitglied wiederhergestellt",
  "membership_category:create": "Mitgliedskategorie angelegt",
  "membership_category:update": "Mitgliedskategorie geändert",
  "import:upload": "Importdatei hochgeladen",
  "import:validate": "Import geprüft",
  "import:select_rows": "Zeilen für Import gewählt",
  "import:commit": "Import durchgeführt",
  "import:cancel": "Import abgebrochen",
};
