IF OBJECT_ID('dbo.Sources') IS NULL
CREATE TABLE dbo.Sources (
    Id INT IDENTITY PRIMARY KEY,
    Code NVARCHAR(40) NOT NULL UNIQUE,
    Name NVARCHAR(80) NOT NULL,
    HomeUrl NVARCHAR(300) NOT NULL,
    Region NVARCHAR(60) NOT NULL,
    IsEnabled BIT NOT NULL DEFAULT 1
);

IF OBJECT_ID('dbo.Runs') IS NULL
CREATE TABLE dbo.Runs (
    Id INT IDENTITY PRIMARY KEY,
    StartedAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
    FinishedAt DATETIME2(0) NULL,
    Status NVARCHAR(20) NOT NULL DEFAULT 'running',
    Error NVARCHAR(1000) NULL
);

IF OBJECT_ID('dbo.RunSources') IS NULL
CREATE TABLE dbo.RunSources (
    RunId INT NOT NULL REFERENCES dbo.Runs(Id) ON DELETE CASCADE,
    SourceId INT NOT NULL REFERENCES dbo.Sources(Id),
    Found INT NOT NULL DEFAULT 0,
    Relevant INT NOT NULL DEFAULT 0,
    NewCount INT NOT NULL DEFAULT 0,
    Matched INT NOT NULL DEFAULT 0,
    Error NVARCHAR(1000) NULL,
    PRIMARY KEY (RunId, SourceId)
);

IF OBJECT_ID('dbo.Vacancies') IS NULL
CREATE TABLE dbo.Vacancies (
    Id INT IDENTITY PRIMARY KEY,
    SourceId INT NOT NULL REFERENCES dbo.Sources(Id),
    ExternalId NVARCHAR(200) NOT NULL,
    Fingerprint CHAR(64) NOT NULL,
    Url NVARCHAR(1000) NOT NULL,
    Title NVARCHAR(400) NOT NULL,
    Company NVARCHAR(300) NOT NULL,
    Location NVARCHAR(400) NOT NULL,
    Country NVARCHAR(10) NOT NULL,
    IsRemote BIT NOT NULL,
    Language NVARCHAR(5) NOT NULL,
    Description NVARCHAR(MAX) NOT NULL,
    EmploymentType NVARCHAR(100) NOT NULL,
    ApplyEmail NVARCHAR(200) NOT NULL,
    ApplyUrl NVARCHAR(1000) NOT NULL,
    PostedAt DATETIME2(0) NULL,
    ExpiresAt DATETIME2(0) NULL,
    FirstSeenAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
    LastSeenAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
    Decision NVARCHAR(20) NOT NULL,
    MatchScore INT NOT NULL,
    Chance INT NOT NULL,
    Analysis NVARCHAR(MAX) NOT NULL,
    CONSTRAINT UQ_Vacancies_Source UNIQUE (SourceId, ExternalId)
);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Vacancies_Decision')
CREATE INDEX IX_Vacancies_Decision ON dbo.Vacancies (Decision, MatchScore DESC) INCLUDE (SourceId, FirstSeenAt);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Vacancies_Fingerprint')
CREATE INDEX IX_Vacancies_Fingerprint ON dbo.Vacancies (Fingerprint);

IF OBJECT_ID('dbo.Applications') IS NULL
CREATE TABLE dbo.Applications (
    Id INT IDENTITY PRIMARY KEY,
    VacancyId INT NOT NULL UNIQUE REFERENCES dbo.Vacancies(Id),
    Method NVARCHAR(10) NOT NULL,
    Status NVARCHAR(20) NOT NULL,
    ToEmail NVARCHAR(200) NOT NULL,
    Subject NVARCHAR(400) NOT NULL,
    LetterText NVARCHAR(MAX) NOT NULL,
    ResumeLanguage NVARCHAR(5) NOT NULL,
    LetterLanguage NVARCHAR(5) NOT NULL,
    ResumeDocx NVARCHAR(400) NOT NULL,
    ResumePdf NVARCHAR(400) NOT NULL,
    Changes NVARCHAR(MAX) NOT NULL,
    CreatedAt DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
    SentAt DATETIME2(0) NULL,
    Outcome NVARCHAR(20) NOT NULL DEFAULT '',
    Error NVARCHAR(1000) NULL
);

IF OBJECT_ID('dbo.Settings') IS NULL
CREATE TABLE dbo.Settings (
    Name NVARCHAR(60) PRIMARY KEY,
    Value NVARCHAR(400) NOT NULL
);

IF COL_LENGTH('dbo.Applications', 'MessageId') IS NULL
ALTER TABLE dbo.Applications ADD MessageId NVARCHAR(300) NOT NULL DEFAULT '';

IF OBJECT_ID('dbo.Replies') IS NULL
CREATE TABLE dbo.Replies (
    Id INT IDENTITY PRIMARY KEY,
    ApplicationId INT NOT NULL REFERENCES dbo.Applications(Id),
    MessageId NVARCHAR(300) NOT NULL UNIQUE,
    FromEmail NVARCHAR(200) NOT NULL,
    FromName NVARCHAR(200) NOT NULL,
    Subject NVARCHAR(400) NOT NULL,
    Body NVARCHAR(MAX) NOT NULL,
    ReceivedAt DATETIME2(0) NOT NULL,
    Kind NVARCHAR(20) NOT NULL,
    MatchedBy NVARCHAR(20) NOT NULL,
    IsRead BIT NOT NULL DEFAULT 0,
    INDEX IX_Replies_Application (ApplicationId)
);
