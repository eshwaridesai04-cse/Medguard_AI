import { ReminderDTO } from '../types/api';

function formatGoogleDate(d: Date): string {
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, '0');
  const day = String(d.getUTCDate()).padStart(2, '0');
  return `${y}${m}${day}`;
}

/**
 * Build an explicit user-clicked Google Calendar event template URL.
 * Uses only minimal non-sensitive metadata and never asks for Google passwords.
 */
export function buildGoogleCalendarUrl(rem: ReminderDTO): string {
  const sched = new Date(rem.scheduled_at);
  const startDay = formatGoogleDate(sched);
  const nextDayDate = new Date(Date.UTC(sched.getUTCFullYear(), sched.getUTCMonth(), sched.getUTCDate() + 1));
  const endDay = formatGoogleDate(nextDayDate);

  const detailsParts = [
    `Follow-up Type: ${rem.reminder_type.replace(/_/g, ' ')}`,
    `Source: ${rem.source_type === 'ai_generated' ? 'AI-generated from medical report' : 'Patient reminder'}`,
  ];
  if (rem.source_report_id) detailsParts.push(`Report Ref: ${rem.source_report_id}`);
  if (rem.source_instruction) detailsParts.push(`Instruction: ${rem.source_instruction.slice(0, 220)}`);

  const params = new URLSearchParams({
    action: 'TEMPLATE',
    text: `MedGuard AI - ${rem.title}`,
    dates: `${startDay}/${endDay}`,
    details: detailsParts.join('\n'),
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}
