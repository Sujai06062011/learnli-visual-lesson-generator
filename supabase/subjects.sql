-- CBSE grades 6 to 12, each with Physics, Chemistry, Biology, Science, and Maths.
-- Paste this into the Supabase SQL editor.
-- It adds rows. It does not delete boards, chapters, topics, or accounts.

insert into public.boards (board_key, name, kind)
values ('cbse', 'CBSE', 'national')
on conflict (board_key) do nothing;

insert into public.grades (board_id, grade_key, label, sort_order)
select boards.id, grades.grade_key, grades.label, grades.sort_order
from public.boards
cross join (
  values
    ('6', 'Class 6', 6),
    ('7', 'Class 7', 7),
    ('8', 'Class 8', 8),
    ('9', 'Class 9', 9),
    ('10', 'Class 10', 10),
    ('11', 'Class 11', 11),
    ('12', 'Class 12', 12)
) as grades(grade_key, label, sort_order)
where boards.board_key = 'cbse'
on conflict (board_id, grade_key) do nothing;

insert into public.subjects (grade_id, subject_key, name)
select grades.id, subjects.subject_key, subjects.name
from public.grades
join public.boards on boards.id = grades.board_id
cross join (
  values
    ('physics', 'Physics'),
    ('chemistry', 'Chemistry'),
    ('biology', 'Biology'),
    ('science', 'Science'),
    ('maths', 'Maths')
) as subjects(subject_key, name)
where boards.board_key = 'cbse'
  and grades.grade_key in ('6', '7', '8', '9', '10', '11', '12')
on conflict (grade_id, subject_key) do nothing;
